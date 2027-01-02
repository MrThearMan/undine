from __future__ import annotations

import asyncio
import json
import sys
import types
import urllib.parse
from inspect import iscoroutine
from typing import Any, NamedTuple
from unittest.mock import AsyncMock, patch

import django
import pytest
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.http.request import MediaType, QueryDict
from django.middleware.csrf import CSRF_SECRET_LENGTH
from django.test import Client
from django.urls import reverse
from graphql import GraphQLError, GraphQLField, GraphQLObjectType, GraphQLSchema, GraphQLString

from tests.helpers import MockRequest, create_multipart_form_data_request, parametrize_helper
from tests.test_http.helpers import call_graphql_view, read_streaming_response, request_error_schema
from undine.http.content_negotiation import add_media_type_param
from undine.http.responses import (
    HttpEventSourcingNotAllowedResponse,
    HttpMethodNotAllowedResponse,
    HttpUnsupportedContentTypeResponse,
)
from undine.http.views import _handle_incremental, graphql_view_async, graphql_view_sync  # noqa: PLC2701
from undine.typing import GQLInfo, RequestMethod


def sync_resolver(obj: Any, info: GQLInfo) -> str:
    return "Hello, World!"


async def async_resolver(obj: Any, info: GQLInfo) -> str:  # noqa: RUF029
    return "Hello, World!"


example_schema = GraphQLSchema(
    query=GraphQLObjectType(
        "Query",
        fields={
            "hello": GraphQLField(
                GraphQLString,
                resolve=sync_resolver,
            ),
        },
    ),
)


example_async_schema = GraphQLSchema(
    query=GraphQLObjectType(
        "Query",
        fields={
            "hello": GraphQLField(
                GraphQLString,
                resolve=async_resolver,
            ),
        },
    ),
)


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "HEAD"])
def test_graphql_view__method_not_allowed(method: RequestMethod, undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method=method,
        accepted_types=[MediaType("*/*")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpMethodNotAllowedResponse)

    assert response.status_code == 405
    assert response["Allow"] == "GET, POST, QUERY"
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response.content.decode() == "Method not allowed"


def test_graphql_view__content_negotiation__get_request(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="GET",
        accepted_types=[MediaType("*/*")],
    )
    request.GET.appendlist("query", "query { hello }")
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__all_types(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("*/*")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__graphql_json(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/graphql-response+json")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__application_json(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/json")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


class ViewParams(NamedTuple):
    is_async: bool


class AcceptedTypeParams(NamedTuple):
    accepted_type: str


VIEWS = parametrize_helper({
    "sync": ViewParams(is_async=False),
    "async": ViewParams(is_async=True),
})

ACCEPTED_TYPES = parametrize_helper({
    "graphql-response+json": AcceptedTypeParams(accepted_type="application/graphql-response+json"),
    "json": AcceptedTypeParams(accepted_type="application/json"),
})


class RequestErrorParams(NamedTuple):
    body: bytes
    status: int
    errors: list[dict[str, Any]]


@pytest.mark.parametrize(
    **parametrize_helper({
        "json body cannot be parsed": RequestErrorParams(
            body=b"not json",
            status=400,
            errors=[
                {
                    "message": "Could not load JSON body.",
                    "extensions": {"status_code": 400, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "json body is not a map": RequestErrorParams(
            body=b"[]",
            status=422,
            errors=[
                {
                    "message": "JSON body should convert to a dictionary.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "missing query": RequestErrorParams(
            body=b'{"qeury": "query { hello }"}',
            status=422,
            errors=[
                {
                    "message": "Could not find GraphQL document or persisted document based on request data.",
                    "extensions": {"status_code": 422, "error_code": "MISSING_GRAPHQL_DOCUMENT_PARAMETER"},
                }
            ],
        ),
        "document cannot be parsed": RequestErrorParams(
            body=b'{"query": "{"}',
            status=400,
            errors=[
                {
                    "message": "Syntax Error: Expected Name, found <EOF>.",
                    "locations": [{"line": 1, "column": 2}],
                    "extensions": {"status_code": 400},
                }
            ],
        ),
        "document does not pass validation": RequestErrorParams(
            body=b'{"query": "query { unknown }"}',
            status=422,
            errors=[{"message": "Cannot query field 'unknown' on type 'Query'.", "extensions": {"status_code": 422}}],
        ),
        "operation cannot be determined": RequestErrorParams(
            body=b'{"query": "query A { hello } query B { hello }"}',
            status=422,
            errors=[
                {
                    "message": "Must provide operation name if query contains multiple operations.",
                    "extensions": {"status_code": 422, "error_code": "MISSING_OPERATION_NAME"},
                }
            ],
        ),
        "variables cannot be coerced": RequestErrorParams(
            body=b'{"query": "query ($value: Int) { hello(value: $value) }", "variables": {"value": "foo"}}',
            status=422,
            errors=[
                {
                    "message": "Variable '$value' has invalid value: Int cannot represent non-integer value: 'foo'",
                    "extensions": {"status_code": 422},
                }
            ],
        ),
        "variables is not a map": RequestErrorParams(
            body=b'{"query": "query Q ($i: Int!) { hello(value: $i) }", "variables": [7]}',
            status=422,
            errors=[
                {
                    "message": "Variables must be a mapping.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "variables is invalid json": RequestErrorParams(
            body=b'{"query": "{ hello }", "variables": "not json"}',
            status=422,
            errors=[
                {
                    "message": "Variables are invalid JSON.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "extensions is not a map": RequestErrorParams(
            body=b'{"query": "{ hello }", "extensions": [1]}',
            status=422,
            errors=[
                {
                    "message": "Extensions must be a mapping.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "query is a number": RequestErrorParams(
            body=b'{"query": 123}',
            status=422,
            errors=[
                {
                    "message": "The `query` parameter must be a string.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "query is a list": RequestErrorParams(
            body=b'{"query": ["{ hello }"]}',
            status=422,
            errors=[
                {
                    "message": "The `query` parameter must be a string.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "operation name is not a string": RequestErrorParams(
            body=b'{"query": "{ hello }", "operationName": ["x"]}',
            status=422,
            errors=[
                {
                    "message": "Operation name must be a string.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "operation name is false": RequestErrorParams(
            body=b'{"query": "{ hello }", "operationName": false}',
            status=422,
            errors=[
                {
                    "message": "Operation name must be a string.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "document id is not a string": RequestErrorParams(
            body=b'{"documentId": 1}',
            status=422,
            errors=[
                {
                    "message": "Document ID must be a string.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "persisted query is not a map": RequestErrorParams(
            body=b'{"extensions": {"persistedQuery": "abc"}}',
            status=422,
            errors=[
                {
                    "message": "The `persistedQuery` extension must be a mapping.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "subscription over http": RequestErrorParams(
            body=b'{"query": "subscription { hello }"}',
            status=422,
            errors=[
                {
                    "message": "Subscriptions are not supported using this protocol.",
                    "extensions": {"status_code": 422, "error_code": "UNSUPPORTED_PROTOCOL_FOR_SUBSCRIPTIONS"},
                }
            ],
        ),
    }),
)
@pytest.mark.parametrize(**ACCEPTED_TYPES)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__request_error(
    *,
    body: bytes,
    status: int,
    errors: list[dict[str, Any]],
    accepted_type: str,
    is_async: bool,
    undine_settings,
) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(method="POST", accepted_types=[MediaType(accepted_type)], body=body)

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == status
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"errors": errors}


class ContentTypeErrorParams(NamedTuple):
    content_type: str | None
    errors: list[dict[str, Any]]


@pytest.mark.parametrize(
    **parametrize_helper({
        "missing": ContentTypeErrorParams(
            content_type=None,
            errors=[
                {
                    "message": "Must provide a 'Content-Type' header.",
                    "extensions": {"status_code": 415, "error_code": "CONTENT_TYPE_MISSING"},
                }
            ],
        ),
        "unsupported": ContentTypeErrorParams(
            content_type="text/plain",
            errors=[
                {
                    "message": "'text/plain' is not a supported content type.",
                    "extensions": {"status_code": 415, "error_code": "UNSUPPORTED_CONTENT_TYPE"},
                }
            ],
        ),
    }),
)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__request_error__content_type(
    content_type: str | None,
    errors: list[dict[str, Any]],
    is_async: bool,
    undine_settings,
) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/graphql-response+json")],
        body=b'{"query": "{ hello }"}',
        content_type=content_type,
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 415
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"errors": errors}


class GetRequestErrorParams(NamedTuple):
    query_params: dict[str, str]
    errors: list[dict[str, Any]]


@pytest.mark.parametrize(
    **parametrize_helper({
        "variables is invalid json": GetRequestErrorParams(
            query_params={"query": "{ hello }", "variables": "not json"},
            errors=[
                {
                    "message": "Variables are invalid JSON.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "persisted query is not a map": GetRequestErrorParams(
            query_params={"extensions": '{"persistedQuery": []}'},
            errors=[
                {
                    "message": "The `persistedQuery` extension must be a mapping.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
        "extensions is not a map": GetRequestErrorParams(
            query_params={"query": "{ hello }", "extensions": "[1]"},
            errors=[
                {
                    "message": "Extensions must be a mapping.",
                    "extensions": {"status_code": 422, "error_code": "REQUEST_DECODING_ERROR"},
                }
            ],
        ),
    }),
)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__request_error__get(
    query_params: dict[str, str],
    errors: list[dict[str, Any]],
    is_async: bool,
    undine_settings,
) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(method="GET", accepted_types=[MediaType("application/graphql-response+json")])
    for key, value in query_params.items():
        request.GET.appendlist(key, value)

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 422
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"errors": errors}


@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__get__empty_optional_parameters(is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(method="GET", accepted_types=[MediaType("application/graphql-response+json")])
    request.GET.appendlist("query", "{ hello }")
    request.GET.appendlist("variables", "")
    request.GET.appendlist("extensions", "")
    request.GET.appendlist("operationName", "")

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


@pytest.mark.parametrize(**ACCEPTED_TYPES)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__request_error__mutation_over_get(accepted_type: str, is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(method="GET", accepted_types=[MediaType(accepted_type)])
    request.GET.appendlist("query", "mutation { hello }")

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 405
    assert response["Allow"] == "POST"
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {
        "errors": [
            {
                "message": "Cannot use HTTP for mutations if not sent as a POST request.",
                "extensions": {
                    "status_code": 405,
                    "error_code": "CANNOT_USE_HTTP_FOR_MUTATIONS_NON_POST_REQUEST",
                },
            },
        ],
    }


class QueryMethodBodyParams(NamedTuple):
    content_type: str
    body: bytes


@pytest.mark.parametrize(
    **parametrize_helper({
        "json": QueryMethodBodyParams(
            content_type="application/json",
            body=b'{"query": "query { hello }"}',
        ),
        "graphql": QueryMethodBodyParams(
            content_type="application/graphql",
            body=b"query { hello }",
        ),
    }),
)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__query_method(content_type: str, body: bytes, is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="QUERY",
        accepted_types=[MediaType("application/graphql-response+json")],
        content_type=content_type,
        body=body,
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__query_method__mutation(is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="QUERY",
        accepted_types=[MediaType("application/graphql-response+json")],
        body=b'{"query": "mutation { hello }"}',
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 405
    assert response["Allow"] == "POST"
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {
        "errors": [
            {
                "message": "Cannot use HTTP for mutations if not sent as a POST request.",
                "extensions": {
                    "status_code": 405,
                    "error_code": "CANNOT_USE_HTTP_FOR_MUTATIONS_NON_POST_REQUEST",
                },
            },
        ],
    }


@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__query_method__form_urlencoded(is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    body = urllib.parse.urlencode({"query": "query { hello }"}, quote_via=urllib.parse.quote).encode("utf-8")

    request = MockRequest(
        method="QUERY",
        accepted_types=[MediaType("application/graphql-response+json")],
        content_type="application/x-www-form-urlencoded",
        body=body,
        POST=QueryDict(body, encoding="utf-8"),
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 415
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {
        "errors": [
            {
                "message": "'application/x-www-form-urlencoded' is not a supported content type.",
                "extensions": {
                    "status_code": 415,
                    "error_code": "UNSUPPORTED_CONTENT_TYPE",
                },
            },
        ],
    }


@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__query_method__multipart_form_data(is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    form_data: dict[str, str | bytes] = {"query": "query { hello }"}
    request = create_multipart_form_data_request(data=form_data)
    request.method = "QUERY"

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 415
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {
        "errors": [
            {
                "message": f"'{request.content_type}' is not a supported content type.",
                "extensions": {
                    "status_code": 415,
                    "error_code": "UNSUPPORTED_CONTENT_TYPE",
                },
            },
        ],
    }


@pytest.mark.skipif(django.VERSION >= (6, 2), reason="Django 6.2 exempts 'QUERY' from CSRF checks.")
def test_graphql_view__query_method__csrf__rejected(undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    client = Client(enforce_csrf_checks=True)
    response = client.generic(
        "QUERY",
        reverse(f"undine:{undine_settings.GRAPHQL_VIEW_NAME}"),
        data=b'{"query": "query { hello }"}',
        content_type="application/json",
        headers={"Accept": "application/graphql-response+json"},
    )

    assert response.status_code == 403


@pytest.mark.skipif(django.VERSION < (6, 2), reason="Django before 6.2 checks CSRF for 'QUERY'.")
def test_graphql_view__query_method__csrf__exempt(undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    client = Client(enforce_csrf_checks=True)
    response = client.generic(
        "QUERY",
        reverse(f"undine:{undine_settings.GRAPHQL_VIEW_NAME}"),
        data=b'{"query": "query { hello }"}',
        content_type="application/json",
        headers={"Accept": "application/graphql-response+json"},
    )

    assert response.status_code == 200
    assert response.json() == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__query_method__csrf_token(undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    csrf_secret = "a" * CSRF_SECRET_LENGTH

    client = Client(enforce_csrf_checks=True)
    client.cookies[settings.CSRF_COOKIE_NAME] = csrf_secret
    response = client.generic(
        "QUERY",
        reverse(f"undine:{undine_settings.GRAPHQL_VIEW_NAME}"),
        data=b'{"query": "query { hello }"}',
        content_type="application/json",
        headers={"Accept": "application/graphql-response+json", "X-CSRFToken": csrf_secret},
    )

    assert response.status_code == 200
    assert response.json() == {"data": {"hello": "Hello, World!"}}


@pytest.mark.parametrize(**ACCEPTED_TYPES)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__execution_error(accepted_type: str, is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType(accepted_type)],
        body=b'{"query": "query { fail }"}',
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == accepted_type

    data = json.loads(response.content.decode())
    assert data == {
        "data": None,
        "errors": [
            {
                "message": "Failed.",
                "path": ["fail"],
                "extensions": {"status_code": 400},
            },
        ],
    }


@pytest.mark.parametrize(**ACCEPTED_TYPES)
@pytest.mark.parametrize(**VIEWS)
def test_graphql_view__execution_error__partial_data(accepted_type: str, is_async: bool, undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType(accepted_type)],
        body=b'{"query": "query { hello maybeFail }"}',
    )

    response = call_graphql_view(request, is_async=is_async)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == accepted_type

    data = json.loads(response.content.decode())
    assert data == {
        "data": {"hello": "Hello, World!", "maybeFail": None},
        "errors": [
            {
                "message": "Failed.",
                "path": ["maybeFail"],
                "extensions": {"status_code": 400},
            },
        ],
    }


def test_graphql_view__content_negotiation__application_xml(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/xml")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 406
    assert response["Accept"] == "application/graphql-response+json, application/json"
    assert response.content.decode() == "Server does not support any of the requested content types."


def test_graphql_view__content_negotiation__form_urlencoded(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    data = {"query": "query { hello }"}
    body = urllib.parse.urlencode(data, quote_via=urllib.parse.quote).encode("utf-8")

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/json")],
        content_type="application/x-www-form-urlencoded",
        body=body,
        POST=QueryDict(body, encoding="utf-8"),
    )

    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__multipart_form_data(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    data: dict[str, str | bytes] = {"query": "query { hello }"}
    request = create_multipart_form_data_request(data=data)

    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__test_html(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema
    undine_settings.GRAPHIQL_ENABLED = True

    request = MockRequest(
        method="GET",
        accepted_types=[MediaType("text/html")],
    )

    response = graphql_view_sync(request)

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "text/html; charset=utf-8"


def test_graphql_view__content_negotiation__unsupported_type(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("text/plain")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpUnsupportedContentTypeResponse)

    assert response.status_code == 406
    assert response["Accept"] == "application/graphql-response+json, application/json"
    assert response.content.decode() == "Server does not support any of the requested content types."


def test_graphql_view__content_negotiation__multiple_types(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        # First type is not supported, so the second type is used.
        accepted_types=[MediaType("text/plain"), MediaType("application/json")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"

    data = json.loads(response.content.decode())
    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__reverse(undine_settings) -> None:
    path = reverse(f"undine:{undine_settings.GRAPHQL_VIEW_NAME}")
    assert path == f"/{undine_settings.GRAPHQL_PATH}"


def test_graphql_view__async_resolver(undine_settings) -> None:
    undine_settings.SCHEMA = example_async_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("*/*")],
        body=b'{"query": "query { hello }"}',
    )
    response = graphql_view_sync(request)  # type: ignore[arg-type]

    assert isinstance(response, HttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())

    assert data == {
        "data": None,
        "errors": [
            {
                "message": "GraphQL execution failed to complete synchronously.",
                "extensions": {
                    "status_code": 500,
                    "error_code": "ASYNC_NOT_SUPPORTED",
                },
            }
        ],
    }


def test_graphql_view__async_resolver__async_endpoint(undine_settings) -> None:
    undine_settings.SCHEMA = example_async_schema
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("*/*")],
        body=b'{"query": "query { hello }"}',
    )
    coro = graphql_view_async(request)  # type: ignore[arg-type]

    assert iscoroutine(coro)

    response = asyncio.run(coro)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"

    data = json.loads(response.content.decode())

    assert data == {"data": {"hello": "Hello, World!"}}


def test_graphql_view__content_negotiation__event_stream(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema
    undine_settings.GRAPHIQL_ENABLED = True
    undine_settings.USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1 = True

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("text/event-stream")],
        body=b'{"query": "query { hello }"}',
    )

    coro = graphql_view_async(request)  # type: ignore[arg-type]

    assert iscoroutine(coro)

    response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "text/event-stream"
    assert response["Connection"] == "keep-alive"
    assert response["Cache-Control"] == "no-cache, no-store, must-revalidate"


def test_graphql_view__content_negotiation__multipart_mixed(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema
    undine_settings.GRAPHIQL_ENABLED = True

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed; subscriptionSpec=1.0")],
        body=b'{"query": "query { hello }"}',
    )

    coro = graphql_view_async(request)  # type: ignore[arg-type]

    assert iscoroutine(coro)

    response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)

    assert response.status_code == 200
    assert response["Content-Type"] == "multipart/mixed; boundary=graphql; subscriptionspec=1.0"


def test_graphql_view__async__parse_error(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("application/json")],
        body=b"not json",
    )

    with patch(
        "undine.http.views.GraphQLRequestParamsParser.run_async",
        new_callable=AsyncMock,
        side_effect=GraphQLError("parse error"),
    ):
        coro = graphql_view_async(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, HttpResponse)
    assert response.status_code == 400
    assert response["Content-Type"] == "application/graphql-response+json"

    data = json.loads(response.content.decode())
    assert data == {
        "errors": [
            {
                "message": "parse error",
                "extensions": {"status_code": 400},
            },
        ],
    }


def test_graphql_view__event_stream__http1_sse_not_allowed(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema
    undine_settings.USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1 = False

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("text/event-stream")],
        body=b'{"query": "query { hello }"}',
        META={"SERVER_PROTOCOL": "HTTP/1.1"},
    )

    coro = graphql_view_async(request)  # type: ignore[arg-type]
    assert iscoroutine(coro)
    response = asyncio.run(coro)

    assert isinstance(response, HttpEventSourcingNotAllowedResponse)
    assert response.status_code == 426
    assert response["Upgrade"] == "HTTP/2.0"


def test_graphql_view__event_stream__parse_error(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema
    undine_settings.USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1 = True

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("text/event-stream")],
        body=b"not json",
    )

    with patch(
        "undine.http.views.GraphQLRequestParamsParser.run_async",
        new_callable=AsyncMock,
        side_effect=GraphQLError("sse parse error"),
    ):
        coro = graphql_view_async(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200
    assert response["Content-Type"] == "text/event-stream"


def test_graphql_view__multipart_mixed_subscription__parse_error(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed; subscriptionSpec=1.0")],
        body=b"not json",
    )

    with patch(
        "undine.http.views.GraphQLRequestParamsParser.run_async",
        new_callable=AsyncMock,
        side_effect=GraphQLError("multipart parse error"),
    ):
        coro = graphql_view_async(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200
    assert response["Content-Type"] == "multipart/mixed; boundary=graphql; subscriptionspec=1.0"


def test_graphql_view__event_stream__request_error(undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema
    undine_settings.USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1 = True

    request = MockRequest(method="POST", accepted_types=[MediaType("text/event-stream")], body=b"not json")

    response = asyncio.run(graphql_view_async(request))  # type: ignore[arg-type]

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200

    chunks = asyncio.run(read_streaming_response(response, count=2))
    assert chunks == [
        b":\n\n",
        (
            b'event: next\ndata: {"errors":[{"message":"Could not load JSON body.",'
            b'"extensions":{"status_code":400,"error_code":"REQUEST_DECODING_ERROR"}}]}\n\n'
        ),
    ]


def test_graphql_view__multipart_mixed_subscription__request_error(undine_settings) -> None:
    undine_settings.SCHEMA = request_error_schema

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed; subscriptionSpec=1.0")],
        body=b"not json",
    )

    response = asyncio.run(graphql_view_async(request))  # type: ignore[arg-type]

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200

    chunks = asyncio.run(read_streaming_response(response, count=2))
    assert chunks == [
        b"\r\n--graphql\r\nContent-Type: application/json\r\n\r\n{}",
        (
            b'\r\n--graphql\r\nContent-Type: application/json\r\n\r\n{"payload":{"errors":[{"message":'
            b'"Could not load JSON body.","extensions":{"status_code":400,"error_code":"REQUEST_DECODING_ERROR"}}]}}'
        ),
    ]


def _make_incremental_mocks():
    """Return a context manager that patches incremental module functions."""
    fake_module = types.ModuleType("undine.transport.incremental")

    async def fake_execute(params, request):  # noqa: RUF029
        yield object()  # type: ignore[misc]

    async def fake_result_to_response(result):  # noqa: RUF029
        yield object()  # type: ignore[misc]

    async def fake_heartbeat(stream):
        async for event in stream:
            yield event

    fake_module.execute_graphql_incremental = fake_execute
    fake_module.result_to_incremental_response = fake_result_to_response
    fake_module.with_incremental_stream_heartbeat = fake_heartbeat

    return patch.dict(sys.modules, {"undine.transport.incremental": fake_module})


def test_graphql_view__incremental__success(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    response_content_type = MediaType("multipart/mixed")
    add_media_type_param(response_content_type, name="boundary", value="graphql")

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed")],
        body=b'{"query": "query { hello }"}',
        response_content_type=response_content_type,
    )

    with _make_incremental_mocks():
        coro = _handle_incremental(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200
    assert response["Content-Type"] == "multipart/mixed; boundary=graphql"
    assert response["Connection"] == "keep-alive"
    assert response["Cache-Control"] == "no-cache, no-store, must-revalidate"


def test_graphql_view__incremental__http_2__no_connection_header(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    response_content_type = MediaType("multipart/mixed")
    add_media_type_param(response_content_type, name="boundary", value="graphql")

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed")],
        body=b'{"query": "query { hello }"}',
        response_content_type=response_content_type,
        META={"SERVER_PROTOCOL": "HTTP/2"},
    )

    with _make_incremental_mocks():
        coro = _handle_incremental(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200

    # 'Connection' is a hop-by-hop header, which is prohibited in HTTP/2 and later.
    assert "Connection" not in response


def test_graphql_view__incremental__parse_error(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    response_content_type = MediaType("multipart/mixed")
    add_media_type_param(response_content_type, name="boundary", value="graphql")

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed")],
        body=b"not json",
        response_content_type=response_content_type,
    )

    with (
        _make_incremental_mocks(),
        patch(
            "undine.http.views.GraphQLRequestParamsParser.run_async",
            new_callable=AsyncMock,
            side_effect=GraphQLError("incremental parse error"),
        ),
    ):
        coro = _handle_incremental(request)  # type: ignore[arg-type]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200
    assert response["Content-Type"] == "multipart/mixed; boundary=graphql"


def test_graphql_view__async__routes_to_incremental(undine_settings) -> None:
    undine_settings.SCHEMA = example_schema

    response_content_type = MediaType("multipart/mixed")
    add_media_type_param(response_content_type, name="boundary", value="graphql")

    request = MockRequest(
        method="POST",
        accepted_types=[MediaType("multipart/mixed")],
        body=b'{"query": "query { hello }"}',
        response_content_type=response_content_type,
    )

    with _make_incremental_mocks():
        # Bypass the decorator so the incremental branch is hit
        coro = graphql_view_async.__wrapped__(request)  # type: ignore[attr-defined]
        assert iscoroutine(coro)
        response = asyncio.run(coro)

    assert isinstance(response, StreamingHttpResponse)
    assert response.status_code == 200
    assert response["Content-Type"] == "multipart/mixed; boundary=graphql"
