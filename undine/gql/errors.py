from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager, suppress
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from django.utils.encoding import force_str
from graphql import ExecutionResult, GraphQLError

from undine.core.logging import log_traceback, logger
from undine.core.reflection import get_traceback
from undine.exceptions import GraphQLErrorGroup
from undine.gql.info import copy_info
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import Collection, Generator

    from django.core.exceptions import ValidationError
    from graphql import FormattedExecutionResult, Node

    from undine.typing import GQLInfo

__all__ = [
    "never_mask_error",
    "should_mask_error",
]


UNMASKED_ERROR_ATTRIBUTE: str = "undine_unmasked_error"
"""Attribute on a masked `GraphQLError` that holds the original error for server-side error reporting."""


def get_error_execution_result(error: GraphQLError | GraphQLErrorGroup | list[GraphQLError]) -> ExecutionResult:
    """For errors after execution has started. Use `get_request_error_result` for errors before it."""
    errors = graphql_errors_hook(_to_error_list(error))
    return ExecutionResult(data=None, errors=errors)


class RequestErrorResult(ExecutionResult):
    """
    A request error happens before execution starts, so its result has no 'data' entry.

    See: https://spec.graphql.org/October2021/#sec-Data
    See: https://http-spec.graphql.org/September2026/#sec-Status-Codes
    """

    __slots__ = ("headers", "status")

    def __init__(self, errors: list[GraphQLError], *, status: int, headers: dict[str, str] | None = None) -> None:
        super().__init__(data=None, errors=errors)
        self.status = status
        self.headers = headers or {}

    @property
    def formatted(self) -> FormattedExecutionResult:
        formatted = super().formatted
        del formatted["data"]  # type: ignore[misc]
        return formatted


def get_request_error_result(
    error: GraphQLError | GraphQLErrorGroup | list[GraphQLError],
    *,
    status: int | None = None,
    headers: dict[str, str] | None = None,
) -> RequestErrorResult:
    error_list = _to_error_list(error)
    if status is None:
        status = _get_request_error_status(error_list)

    _set_status_code_extension(error_list, status=status)
    errors = graphql_errors_hook(error_list)
    return RequestErrorResult(errors=errors, status=status, headers=headers)


def should_mask_error(error: GraphQLError) -> bool:
    """Should the given error be masked before it's sent to the client?"""
    return error.original_error is not None and not isinstance(error.original_error, GraphQLError)


def never_mask_error(error: GraphQLError) -> bool:
    """Set as the `ERROR_MASKING_PREDICATE` setting to turn off error masking."""
    return False


@contextmanager
def graphql_error_path(info: GQLInfo, *, key: str | int | None = None) -> Generator[GQLInfo, None, None]:
    """Context manager that sets the path of all GraphQL errors raised during its context."""
    if key is not None:
        info = copy_info(info, path=info.path.add_key(key))
    try:
        yield info

    except GraphQLError as error:
        if error.path is None:
            error.path = info.path.as_list()
        raise

    except GraphQLErrorGroup as error_group:
        for err in error_group.flatten():
            if err.path is None:
                err.path = info.path.as_list()
        raise


def graphql_errors_hook(errors: list[GraphQLError] | None) -> list[GraphQLError]:
    """Handle GraphQL errors before adding them to the response."""
    if not errors:
        return errors or []

    for error in errors:
        extensions: dict[str, Any] = error.extensions  # type: ignore[assignment]

        if error.original_error is None or isinstance(error.original_error, GraphQLError):
            extensions.setdefault("status_code", HTTPStatus.BAD_REQUEST)
        else:
            extensions.setdefault("status_code", HTTPStatus.INTERNAL_SERVER_ERROR)

        if error.__traceback__ is not None:
            log_traceback(error.__traceback__)

        if undine_settings.ERROR_MASKING_PREDICATE(error):
            logger.error("Masked error: %s", error.original_error or error.message)
            mask_error(error)

        elif error.__traceback__ is not None and undine_settings.INCLUDE_ERROR_TRACEBACK:
            extensions["traceback"] = get_traceback(error.__traceback__)

    # Sort the error list in order to make it deterministic
    errors.sort(key=lambda err: (err.locations or [], err.path or [], err.message))
    return errors


def mask_error(error: GraphQLError) -> None:
    """Replace the contents of the given error that could leak internal details with a generic message."""
    status_code = error.extensions.get("status_code", HTTPStatus.INTERNAL_SERVER_ERROR)  # type: ignore[union-attr]

    error.message = undine_settings.ERROR_MASKING_MESSAGE
    error.args = (error.message,)
    error.extensions = {"status_code": status_code}
    setattr(error, UNMASKED_ERROR_ATTRIBUTE, error.original_error)
    error.original_error = None


def get_unmasked_error(error: GraphQLError) -> Exception:
    """
    The exception behind the given GraphQL error, for reporting it to an error tracker.

    Masking removes the original error from the GraphQL error so that it cannot reach the client.
    The original error is kept aside so that error trackers can still report the actual failure
    instead of the generic masking message.
    """
    unmasked_error: Exception | None = getattr(error, UNMASKED_ERROR_ATTRIBUTE, None)
    return unmasked_error or error.original_error or error


def located_validation_error(
    error: ValidationError,
    nodes: Collection[Node],
    path: list[str | int],
) -> GraphQLErrorGroup:
    """Transform a Django ValidationError into GraphQL errors for each message in the error."""
    code = (getattr(error, "code", None) or "").upper()
    error_messages = get_validation_error_messages(error)

    errors: list[GraphQLError] = []
    for field, messages in error_messages.items():
        for message in messages:
            error_path = path.copy()
            if field:
                error_path += field.split(".")

            extensions: dict[str, Any] = {"status_code": HTTPStatus.BAD_REQUEST}
            if code:
                extensions["error_code"] = code

            graphql_error = GraphQLError(message=message, nodes=nodes, path=error_path, extensions=extensions)
            errors.append(graphql_error)

    return GraphQLErrorGroup(errors=errors)


def get_validation_error_messages(validation_error: ValidationError) -> dict[str, list[str]]:
    """
    Get dict of error fields to messages inside the given ValidationError.

    >>> get_validation_error_messages(ValidationError("foo"))
    {"": ["foo"]}
    >>> get_validation_error_messages(ValidationError({"foo": "bar"}))
    {"foo": ["bar"]}
    >>> get_validation_error_messages(ValidationError({"foo": ["bar", "baz"]}))
    {"foo": ["bar", "baz"]}
    """
    error_messages: dict[str, list[str]] = defaultdict(list)  # path -> list of messages

    if hasattr(validation_error, "message"):
        message = validation_error.message
        if validation_error.params:
            with suppress(KeyError):  # Allow for mismatching params
                message %= validation_error.params

        error_messages[""].append(force_str(message))
        return error_messages

    if hasattr(validation_error, "error_dict"):
        for field, errors in validation_error.error_dict.items():
            for error in errors:
                sub_messages = get_validation_error_messages(error)
                for path, messages in sub_messages.items():
                    key = f"{field}.{path}" if path else field
                    error_messages[key].extend(messages)

        return error_messages

    for error in validation_error.error_list:
        sub_messages = get_validation_error_messages(error)
        for path, messages in sub_messages.items():
            error_messages[path].extend(messages)

    return error_messages


def _to_error_list(error: GraphQLError | GraphQLErrorGroup | list[GraphQLError]) -> list[GraphQLError]:
    if isinstance(error, list):
        return error

    if isinstance(error, GraphQLErrorGroup):
        return list(error.flatten())

    return [error]


def _get_request_error_status(errors: list[GraphQLError]) -> int:
    # 'GraphQLStatusError' keeps a status given to its constructor only in its extensions.
    for error in errors:
        status = (error.extensions or {}).get("status_code")
        if isinstance(status, int):
            return status

    return HTTPStatus.BAD_REQUEST


def _set_status_code_extension(errors: list[GraphQLError], *, status: int) -> None:
    """Set the status code of the response to the errors, so that clients see only one status code."""
    for error in errors:
        # A new dict, since an error can share its extensions with another error.
        error.extensions = {**(error.extensions or {}), "status_code": status}
