from __future__ import annotations

import logging
from http import HTTPStatus
from typing import NamedTuple

import pytest
from django.core.exceptions import ValidationError
from graphql import GraphQLError

from tests.helpers import mock_gql_info, parametrize_helper
from undine.exceptions import (
    GraphQLAsyncNotSupportedError,
    GraphQLErrorGroup,
    GraphQLMissingQueryError,
    GraphQLPersistedDocumentNotFoundError,
    GraphQLUnexpectedError,
)
from undine.gql.errors import (
    RequestErrorResult,
    get_error_execution_result,
    get_request_error_result,
    get_unmasked_error,
    get_validation_error_messages,
    graphql_error_path,
    graphql_errors_hook,
    located_validation_error,
    never_mask_error,
)

pytestmark = [
    pytest.mark.django_db,
]


class ValidationErrorTestParams(NamedTuple):
    error: ValidationError
    output: dict[str, list[str]]


@pytest.mark.parametrize(
    **parametrize_helper({
        "one error": ValidationErrorTestParams(
            error=ValidationError("foo"),
            output={"": ["foo"]},
        ),
        "two errors": ValidationErrorTestParams(
            error=ValidationError(["foo", "bar"]),
            output={"": ["foo", "bar"]},
        ),
        "keyed error": ValidationErrorTestParams(
            error=ValidationError({"foo": "bar"}),
            output={"foo": ["bar"]},
        ),
        "two keyed errors": ValidationErrorTestParams(
            error=ValidationError({"foo": "bar", "fizz": "buzz"}),
            output={"foo": ["bar"], "fizz": ["buzz"]},
        ),
        "two keyed errors list": ValidationErrorTestParams(
            error=ValidationError({"foo": ["bar", "baz"]}),
            output={"foo": ["bar", "baz"]},
        ),
        "nested": ValidationErrorTestParams(
            error=ValidationError({"foo": [ValidationError("bar")]}),
            output={"foo": ["bar"]},
        ),
        "nested multiple": ValidationErrorTestParams(
            error=ValidationError({"foo": [ValidationError("bar"), ValidationError("baz")]}),
            output={"foo": ["bar", "baz"]},
        ),
        "nested list": ValidationErrorTestParams(
            error=ValidationError({"foo": [ValidationError([ValidationError("baz")])]}),
            output={"foo": ["baz"]},
        ),
        "nested dicts": ValidationErrorTestParams(
            # ValidationError doesn't retain key for the second level dicts.
            error=ValidationError({"foo": [ValidationError({"bar": ValidationError("baz")})]}),
            output={"foo": ["baz"]},
        ),
        "params": ValidationErrorTestParams(
            error=ValidationError("%(foo)s", params={"foo": "bar"}),
            output={"": ["bar"]},
        ),
        "params nested": ValidationErrorTestParams(
            error=ValidationError({"foo": [ValidationError("%(foo)s", params={"foo": "bar"})]}),
            output={"foo": ["bar"]},
        ),
    })
)
def test_get_validation_error_messages(error, output) -> None:
    assert get_validation_error_messages(error) == output


def test_graphql_error_path__graphql_error_gets_path() -> None:
    info = mock_gql_info()
    msg = "test error"
    with pytest.raises(GraphQLError) as exc_info, graphql_error_path(info):
        raise GraphQLError(msg)
    assert exc_info.value.path is not None


def test_graphql_error_path__error_group_gets_path() -> None:
    info = mock_gql_info()
    error = GraphQLError("group error")
    group = GraphQLErrorGroup(errors=[error])
    with pytest.raises(GraphQLErrorGroup), graphql_error_path(info):
        raise group
    assert error.path is not None


def test_graphql_error_path__with_key() -> None:
    info = mock_gql_info()
    msg = "with key"
    with pytest.raises(GraphQLError) as exc_info, graphql_error_path(info, key="field"):
        raise GraphQLError(msg)
    assert exc_info.value.path is not None


def test_graphql_errors_hook__empty() -> None:
    assert graphql_errors_hook([]) == []


def test_graphql_errors_hook__graphql_original_error() -> None:
    inner = GraphQLError("inner")
    outer = GraphQLError("outer", original_error=inner)
    result = graphql_errors_hook([outer])
    assert result[0].extensions["status_code"] == 400


def test_graphql_errors_hook__non_graphql_original_error() -> None:
    inner = ValueError("inner")
    outer = GraphQLError("outer", original_error=inner)
    result = graphql_errors_hook([outer])
    assert result[0].extensions["status_code"] == 500


def test_graphql_errors_hook__masks_server_errors() -> None:
    inner = ValueError("DB password is hunter2")
    outer = GraphQLError("DB password is hunter2", path=["field"], original_error=inner)

    result = graphql_errors_hook([outer])

    assert result[0].formatted == {
        "message": "Unexpected error.",
        "path": ["field"],
        "extensions": {"status_code": 500},
    }
    assert result[0].original_error is None


def test_graphql_errors_hook__masking_keeps_the_original_error_for_error_reporting() -> None:
    """An error tracker must report the actual failure, not the message the client receives."""
    inner = ValueError("DB password is hunter2")
    outer = GraphQLError("DB password is hunter2", original_error=inner)

    result = graphql_errors_hook([outer])

    assert result[0].original_error is None
    assert get_unmasked_error(result[0]) is inner


def test_get_unmasked_error__error_was_not_masked() -> None:
    inner = GraphQLError("inner")
    outer = GraphQLError("outer", original_error=inner)

    assert get_unmasked_error(outer) is inner


def test_get_unmasked_error__error_has_no_original_error() -> None:
    error = GraphQLError("Task name is too long")

    assert get_unmasked_error(error) is error


def test_graphql_errors_hook__masking_drops_other_extensions() -> None:
    inner = ValueError("DB password is hunter2")
    outer = GraphQLError("outer", original_error=inner, extensions={"error_code": "hunter2"})

    result = graphql_errors_hook([outer])

    assert result[0].extensions == {"status_code": 500}


def test_graphql_errors_hook__does_not_mask_client_errors() -> None:
    error = GraphQLError("Task name is too long", extensions={"error_code": "VALIDATION_ERROR"})

    result = graphql_errors_hook([error])

    assert result[0].formatted == {
        "message": "Task name is too long",
        "extensions": {"error_code": "VALIDATION_ERROR", "status_code": 400},
    }


def test_graphql_errors_hook__does_not_mask_deliberate_server_errors() -> None:
    error = GraphQLAsyncNotSupportedError()

    result = graphql_errors_hook([error])

    assert result[0].formatted == {
        "message": "GraphQL execution failed to complete synchronously.",
        "extensions": {"status_code": 500, "error_code": "ASYNC_NOT_SUPPORTED"},
    }


def test_graphql_errors_hook__masking_logs_the_wrapped_exception(caplog) -> None:
    try:
        msg = "DB password is hunter2"
        raise ValueError(msg)  # noqa: TRY301
    except ValueError as exc:
        error = GraphQLUnexpectedError(original_error=exc)

    with caplog.at_level(logging.ERROR, logger="undine"):
        result = graphql_errors_hook([error])

    assert result[0].message == "Unexpected error."

    messages = [record.message for record in caplog.records]
    assert messages == ["Masked error: DB password is hunter2"]


def test_graphql_errors_hook__masking_message(undine_settings) -> None:
    undine_settings.ERROR_MASKING_MESSAGE = "Something went wrong."

    error = GraphQLError("outer", original_error=ValueError("inner"))

    result = graphql_errors_hook([error])

    assert result[0].message == "Something went wrong."


def test_graphql_errors_hook__masking_predicate(undine_settings) -> None:
    def mask_client_errors(error: GraphQLError) -> bool:
        return error.extensions["status_code"] == HTTPStatus.BAD_REQUEST

    undine_settings.ERROR_MASKING_PREDICATE = mask_client_errors

    client_error = GraphQLError("client error")
    server_error = GraphQLError("server error", original_error=ValueError("inner"))

    result = graphql_errors_hook([client_error, server_error])

    assert [error.message for error in result] == ["Unexpected error.", "server error"]


def test_graphql_errors_hook__masking_logs_error_and_traceback(undine_settings, caplog) -> None:
    undine_settings.INCLUDE_ERROR_TRACEBACK = True

    try:
        msg = "DB password is hunter2"
        raise ValueError(msg)  # noqa: TRY301
    except ValueError as exc:
        error = GraphQLError(str(exc), original_error=exc)

    with caplog.at_level(logging.DEBUG, logger="undine"):
        result = graphql_errors_hook([error])

    assert result[0].formatted == {
        "message": "Unexpected error.",
        "extensions": {"status_code": 500},
    }

    messages = [record.message for record in caplog.records]
    assert "Masked error: DB password is hunter2" in messages
    assert any("raise ValueError(msg)" in message for message in messages)


def test_located_validation_error__simple() -> None:
    error = ValidationError("Invalid value", code="invalid")
    result = located_validation_error(error, nodes=[], path=["field"])
    assert isinstance(result, GraphQLErrorGroup)
    errors = list(result.flatten())
    assert len(errors) == 1
    assert "Invalid value" in errors[0].message


def test_located_validation_error__with_field() -> None:
    error = ValidationError({"name": [ValidationError("Too long", code="max_length")]})
    result = located_validation_error(error, nodes=[], path=["parent"])
    errors = list(result.flatten())
    assert any("Too long" in e.message for e in errors)


def test_get_error_execution_result__list() -> None:
    errors = [GraphQLError("a"), GraphQLError("b")]
    result = get_error_execution_result(errors)
    assert result.data is None
    assert len(result.errors) == 2


def test_get_error_execution_result__error_group() -> None:
    group = GraphQLErrorGroup(errors=[GraphQLError("g")])
    result = get_error_execution_result(group)
    assert result.data is None
    assert len(result.errors) == 1


def test_get_error_execution_result__single() -> None:
    error = GraphQLError("single")
    result = get_error_execution_result(error)
    assert result.data is None
    assert len(result.errors) == 1


def test_request_error_result__formatted() -> None:
    error = GraphQLError("error", extensions={"status_code": 400})
    result = RequestErrorResult(errors=[error], status=HTTPStatus.BAD_REQUEST)

    assert result.formatted == {"errors": [{"message": "error", "extensions": {"status_code": 400}}]}
    assert result.status == HTTPStatus.BAD_REQUEST
    assert result.headers == {}


def test_get_request_error_result__explicit_status() -> None:
    error = GraphQLMissingQueryError()
    result = get_request_error_result(error, status=HTTPStatus.METHOD_NOT_ALLOWED, headers={"Allow": "POST"})

    assert result.status == HTTPStatus.METHOD_NOT_ALLOWED
    assert result.headers == {"Allow": "POST"}
    assert result.formatted == {
        "errors": [
            {
                "message": "Request data must contain a `query` string describing the graphql document.",
                "extensions": {"status_code": 405, "error_code": "MISSING_GRAPHQL_QUERY_PARAMETER"},
            },
        ],
    }


def test_get_request_error_result__status_from_error() -> None:
    error = GraphQLPersistedDocumentNotFoundError(document_id="foo")
    result = get_request_error_result(error)

    assert result.status == HTTPStatus.NOT_FOUND


def test_get_request_error_result__status_from_first_error_with_status() -> None:
    errors = [GraphQLError("a"), GraphQLMissingQueryError(), GraphQLPersistedDocumentNotFoundError(document_id="foo")]
    result = get_request_error_result(errors)

    assert result.status == HTTPStatus.UNPROCESSABLE_ENTITY
    assert [error.extensions["status_code"] for error in result.errors] == [422, 422, 422]


def test_get_request_error_result__no_status() -> None:
    errors = [GraphQLError("a", extensions={"status_code": "foo"}), GraphQLError("b")]
    result = get_request_error_result(errors)

    assert result.status == HTTPStatus.BAD_REQUEST
    assert [error.extensions["status_code"] for error in result.errors] == [400, 400]


def test_get_request_error_result__does_not_change_shared_extensions() -> None:
    extensions = {"foo": "bar"}
    error = GraphQLError("a", extensions=extensions)
    result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    assert result.errors[0].extensions == {"foo": "bar", "status_code": 422}
    assert extensions == {"foo": "bar"}


def test_get_request_error_result__error_group() -> None:
    group = GraphQLErrorGroup(errors=[GraphQLError("a"), GraphQLError("b")])
    result = get_request_error_result(group, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    assert result.formatted == {
        "errors": [
            {"message": "a", "extensions": {"status_code": 422}},
            {"message": "b", "extensions": {"status_code": 422}},
        ],
    }


def test_graphql_errors_hook__with_traceback(undine_settings) -> None:
    undine_settings.INCLUDE_ERROR_TRACEBACK = True
    undine_settings.ERROR_MASKING_PREDICATE = never_mask_error

    try:
        msg = "inner"
        raise ValueError(msg)  #  noqa: TRY301
    except ValueError as exc:
        error = GraphQLError("outer", original_error=exc)
        error.__traceback__ = exc.__traceback__

    result = graphql_errors_hook([error])
    assert "traceback" in result[0].extensions


def test_graphql_error_path__error_already_has_path() -> None:
    info = mock_gql_info()
    error = GraphQLError("test", path=["existing"])
    with pytest.raises(GraphQLError) as exc_info, graphql_error_path(info):
        raise error
    assert exc_info.value.path == ["existing"]


def test_graphql_error_path__error_group_already_has_path() -> None:
    info = mock_gql_info()
    error = GraphQLError("test", path=["existing"])
    group = GraphQLErrorGroup(errors=[error])
    with pytest.raises(GraphQLErrorGroup), graphql_error_path(info):
        raise group
    assert error.path == ["existing"]


def test_graphql_errors_hook__traceback_no_include(undine_settings) -> None:
    undine_settings.INCLUDE_ERROR_TRACEBACK = False
    undine_settings.ERROR_MASKING_PREDICATE = never_mask_error

    try:
        msg = "inner"
        raise ValueError(msg)  # noqa: TRY301
    except ValueError as exc:
        error = GraphQLError("outer", original_error=exc)
        error.__traceback__ = exc.__traceback__

    result = graphql_errors_hook([error])
    assert "traceback" not in result[0].extensions
