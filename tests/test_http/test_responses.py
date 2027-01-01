from __future__ import annotations

from http import HTTPStatus
from typing import NamedTuple

import pytest
from django.http.request import MediaType
from django.http.response import ResponseHeaders
from graphql import ExecutionResult, GraphQLError

from tests.helpers import parametrize_helper
from undine.gql.errors import RequestErrorResult
from undine.http.responses import (
    HttpEventSourcingNotAllowedResponse,
    HttpMethodNotAllowedResponse,
    HttpUnsupportedContentTypeResponse,
    graphql_result_response,
)


def test_http_method_not_allowed_response() -> None:
    response = HttpMethodNotAllowedResponse(["GET", "POST"])

    assert response.status_code == 405
    assert response["Allow"] == "GET, POST"
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response.content.decode() == "Method not allowed"


def test_http_unsupported_content_type_response() -> None:
    response = HttpUnsupportedContentTypeResponse(["text/html", "application/json"])

    assert response.status_code == 406
    assert response["Accept"] == "text/html, application/json"
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response.content.decode() == "Server does not support any of the requested content types."


def test_http_event_sourcing_not_allowed_response() -> None:
    response = HttpEventSourcingNotAllowedResponse()

    assert response.status_code == 426
    assert response["Upgrade"] == "HTTP/2.0"
    assert response["Connection"] == "Upgrade"
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response.content.decode() == "Cannot use Server-Sent Events with HTTP protocol lower than 2.0."


def test_graphql_result_response() -> None:
    result = ExecutionResult(data={"hello": "world"})
    response = graphql_result_response(result, content_type=MediaType("application/json"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.content.decode() == '{"data":{"hello":"world"}}'


class RequestErrorContentTypeParams(NamedTuple):
    content_type: MediaType | None
    expected_content_type: str


@pytest.mark.parametrize(
    **parametrize_helper({
        "no content type": RequestErrorContentTypeParams(
            content_type=None,
            expected_content_type="application/graphql-response+json",
        ),
        "json": RequestErrorContentTypeParams(
            content_type=MediaType("application/json"),
            expected_content_type="application/graphql-response+json",
        ),
        "graphql-response+json": RequestErrorContentTypeParams(
            content_type=MediaType("application/graphql-response+json"),
            expected_content_type="application/graphql-response+json",
        ),
        "other": RequestErrorContentTypeParams(
            content_type=MediaType("text/plain"),
            expected_content_type="text/plain",
        ),
    }),
)
def test_graphql_result_response__request_error(content_type: MediaType | None, expected_content_type: str) -> None:
    error = GraphQLError("error", extensions={"status_code": 405})
    result = RequestErrorResult(errors=[error], status=HTTPStatus.METHOD_NOT_ALLOWED, headers={"Allow": "POST"})
    headers = ResponseHeaders({"X-Foo": "bar"})

    response = graphql_result_response(result, content_type=content_type, headers=headers)

    assert response.status_code == 405
    assert response["Allow"] == "POST"
    assert response["X-Foo"] == "bar"
    assert response["Content-Type"] == expected_content_type
    assert response.content.decode() == '{"errors":[{"message":"error","extensions":{"status_code":405}}]}'
