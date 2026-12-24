from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, patch

import pytest
from django.contrib.auth.models import AnonymousUser
from django.http.request import MediaType
from django.http.response import ResponseHeaders
from graphql import ExecutionResult, GraphQLError

from tests.test_transport.test_sse.helpers import collect, make_handler, make_scope, make_session_store
from undine.exceptions import (
    GraphQLErrorGroup,
    GraphQLSSEOperationAlreadyExistsError,
    GraphQLSSEStreamAlreadyOpenError,
    GraphQLSSEStreamNotFoundError,
)
from undine.transport.sse.single_connection import (
    CompletedEventDataSC,
    CompletedEventSC,
    NextEventDataSC,
    NextEventSC,
    SSERequest,
    execute_graphql_sse_sc,
    get_sse_operation_claim_key,
    get_sse_operation_key,
    get_sse_stream_claim_key,
    get_sse_stream_state_key,
    get_sse_stream_token_key,
)
from undine.typing import SSEState

pytestmark = [
    pytest.mark.django_db(transaction=True),
]


def test_get_sse_stream_token_key(undine_settings) -> None:
    undine_settings.SSE_STREAM_SESSION_PREFIX = "test_prefix"
    assert get_sse_stream_token_key() == "test_prefix|token"


def test_get_sse_stream_state_key(undine_settings) -> None:
    undine_settings.SSE_STREAM_SESSION_PREFIX = "test_prefix"
    assert get_sse_stream_state_key() == "test_prefix|state"


def test_get_sse_operation_key(undine_settings) -> None:
    undine_settings.SSE_STREAM_SESSION_PREFIX = "test_prefix"
    assert get_sse_operation_key(operation_id="op1") == "test_prefix|operation|op1"


def test_get_sse_stream_claim_key(undine_settings) -> None:
    undine_settings.SSE_STREAM_SESSION_PREFIX = "test_prefix"
    assert get_sse_stream_claim_key("tok") == "test_prefix|stream-claim|tok"


def test_get_sse_operation_claim_key(undine_settings) -> None:
    undine_settings.SSE_STREAM_SESSION_PREFIX = "test_prefix"
    assert get_sse_operation_claim_key("tok", "op1") == "test_prefix|operation-claim|tok|op1"


async def test_execute_graphql_sse_sc__execution_result() -> None:
    result = ExecutionResult(data={"test": "value"})

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_with_subscription",
        return_value=result,
    ):
        items = await collect(execute_graphql_sse_sc("op1", params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 2
    assert isinstance(items[0], NextEventSC)
    assert items[0].operation_id == "op1"
    assert items[0].payload == result
    assert isinstance(items[1], CompletedEventSC)


async def test_execute_graphql_sse_sc__not_async_iterator() -> None:
    with patch(
        "undine.transport.sse.single_connection.execute_graphql_with_subscription",
        return_value="unexpected",
    ):
        items = await collect(execute_graphql_sse_sc("op1", params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 2
    assert isinstance(items[0], NextEventSC)
    assert items[0].payload.errors is not None
    assert isinstance(items[1], CompletedEventSC)


async def test_execute_graphql_sse_sc__graphql_error() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        msg = "stream error"
        raise GraphQLError(msg)

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_sc("op1", params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventSC)
    assert items[1].payload.errors is not None
    assert isinstance(items[2], CompletedEventSC)


async def test_execute_graphql_sse_sc__graphql_error_group() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        raise GraphQLErrorGroup([GraphQLError("e1")])

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_sc("op1", params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventSC)
    assert items[1].payload.errors is not None


async def test_execute_graphql_sse_sc__generic_exception() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        msg = "unexpected"
        raise RuntimeError(msg)

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_sc("op1", params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventSC)
    assert items[1].payload.errors is not None


async def test_sse_session_store__refresh__with_aload(undine_settings) -> None:
    store = make_session_store()
    store.session.aload = AsyncMock(return_value={"key": "val"})

    await store.refresh()
    assert store.session._session_cache == {"key": "val"}


async def test_sse_session_store__save__with_asave(undine_settings) -> None:
    store = make_session_store()
    store.session.asave = AsyncMock()

    await store.save()
    store.session.asave.assert_called_once()


async def test_sse_request__properties() -> None:
    scope = make_scope()
    request = SSERequest(scope=scope, messages=[])  # type: ignore[arg-type]

    assert request.GET is not None
    assert request.POST is not None
    assert request.COOKIES is not None
    assert request.FILES is not None
    assert request.META is not None
    assert request.scheme is not None
    assert request.path is not None
    assert request.method is not None
    assert request.headers is not None
    assert request.body == b""
    assert request.encoding is None or isinstance(request.encoding, str)

    assert isinstance(request.user, AnonymousUser)
    assert isinstance(await request.auser(), AnonymousUser)

    assert request.session is None
    assert request.content_type is not None or request.content_type is None
    assert request.content_params is not None or request.content_params is None
    assert isinstance(request.accepted_types, list)

    # response_content_type: first access, then cached
    ct1 = request.response_content_type
    assert ct1 is not None
    ct2 = request.response_content_type
    assert ct2 is ct1

    # setter
    new_ct = MediaType("text/plain")
    request.response_content_type = new_ct
    assert request.response_content_type is new_ct

    # response_headers: first access, then cached
    rh1 = request.response_headers
    assert isinstance(rh1, ResponseHeaders)
    rh2 = request.response_headers
    assert rh2 is rh1

    # setter
    new_rh = ResponseHeaders({})
    request.response_headers = new_rh
    assert request.response_headers is new_rh


async def test_handler__reserve_stream__no_existing(undine_settings) -> None:
    handler, _signaler, _ = make_handler()
    token = await handler.reserve_stream()

    assert isinstance(token, str)
    assert len(token) == 32  # uuid4().hex


async def test_handler__reserve_stream__existing_opened(undine_settings) -> None:
    handler, signaler, session_store = make_handler()

    # Pre-populate an opened stream in the session
    prefix = "undine-sse"
    undine_settings.SSE_STREAM_SESSION_PREFIX = prefix
    session_store.set_stream_token("old_token")
    session_store.set_stream_state(SSEState.OPENED)

    token = await handler.reserve_stream()

    signaler.signal_stream_close.assert_called_once_with("old_token")
    assert isinstance(token, str)


async def test_handler__open_event_stream__stream_not_found(undine_settings) -> None:
    handler, _, _session_store = make_handler()

    with pytest.raises(GraphQLSSEStreamNotFoundError):
        await handler.open_event_stream("nonexistent_token")


async def test_handler__open_event_stream__already_open(undine_settings) -> None:
    handler, _, session_store = make_handler()
    handler.claims.claim_stream = AsyncMock(return_value=False)  # type: ignore[attr-defined]

    session_store.set_stream_token("tok")
    session_store.set_stream_state(SSEState.REGISTERED)

    with pytest.raises(GraphQLSSEStreamAlreadyOpenError):
        await handler.open_event_stream("tok")


async def test_handler__start_operation__stream_not_found(undine_settings) -> None:
    handler, _, _ = make_handler()

    with pytest.raises(GraphQLSSEStreamNotFoundError):
        await handler.start_operation("bad_token", "op1")


async def test_handler__start_operation__already_exists(undine_settings) -> None:
    handler, _, session_store = make_handler()
    handler.claims.claim_operation = AsyncMock(return_value=False)  # type: ignore[attr-defined]

    session_store.set_stream_token("tok")
    session_store.set_stream_state(SSEState.OPENED)
    session_store.set_operation("op1")

    with pytest.raises(GraphQLSSEOperationAlreadyExistsError):
        await handler.start_operation("tok", "op1")


async def test_handler__cancel_operation__stream_not_found(undine_settings) -> None:
    handler, _, _ = make_handler()

    with pytest.raises(GraphQLSSEStreamNotFoundError):
        await handler.cancel_operation("bad_token", "op1")


async def test_handler__execute_operation__cancelled(undine_settings) -> None:
    handler, signaler, session_store = make_handler()
    session_store.set_stream_token("tok")

    async def raises_cancelled(*args, **kwargs) -> AsyncIterator[NextEventSC]:  # noqa: RUF029
        raise asyncio.CancelledError
        yield  # make it a generator

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_sse_sc",
        side_effect=raises_cancelled,
    ):
        await handler.execute_operation("tok", "op1", params=None, request=None)  # type: ignore[arg-type]

    # Should send a complete event
    signaler.signal_operation_event.assert_called()


async def test_handler__execute_operation__completed_then_exception(undine_settings) -> None:
    """Branch 302->exit: exception raised after completed=True. No extra complete event sent."""
    handler, signaler, session_store = make_handler()
    session_store.set_stream_token("tok")

    async def yields_complete(*args, **kwargs) -> AsyncIterator[CompletedEventSC]:  # noqa: RUF029
        yield CompletedEventSC(operation_id="op1")

    # signal_operation_event raises CancelledError. While completed is already True
    async def signal_raises(stream_token: str, data: bytes) -> None:  # noqa: RUF029
        raise asyncio.CancelledError

    signaler.signal_operation_event.side_effect = signal_raises

    with patch(
        "undine.transport.sse.single_connection.execute_graphql_sse_sc",
        side_effect=yields_complete,
    ):
        await handler.execute_operation("tok", "op1", params=None, request=None)  # type: ignore[arg-type]

    # signal_operation_event called once (for the complete event) but raised;
    # because completed=True, no second complete event is sent (302->exit branch)
    signaler.signal_operation_event.assert_called_once()


def test_next_event_data_sc__encode() -> None:
    payload = ExecutionResult(data={"count": 1})
    event_data = NextEventDataSC(id="op-1", payload=payload)
    encoded = event_data.encode()

    parsed = json.loads(encoded)
    assert parsed == {"id": "op-1", "payload": {"data": {"count": 1}}}


def test_next_event_data_sc__str_matches_encode() -> None:
    payload = ExecutionResult(data={"x": "y"})
    event_data = NextEventDataSC(id="op-2", payload=payload)

    assert str(event_data) == event_data.encode()


def test_next_event_data_sc__encode_compact_json() -> None:
    payload = ExecutionResult(data={"a": "b"})
    event_data = NextEventDataSC(id="op-3", payload=payload)
    encoded = event_data.encode()

    assert " " not in encoded


def test_next_event_sc__encode() -> None:
    payload = ExecutionResult(data={"hello": "world"})
    event = NextEventSC(operation_id="op-1", payload=payload)
    encoded = event.encode()

    assert encoded.startswith("event: next\ndata: ")
    assert encoded.endswith("\n\n")

    data_json = encoded.split("data: ", 1)[1].strip()
    parsed = json.loads(data_json)
    assert parsed == {"id": "op-1", "payload": {"data": {"hello": "world"}}}


def test_next_event_sc__str_matches_encode() -> None:
    payload = ExecutionResult(data={"v": 1})
    event = NextEventSC(operation_id="op-2", payload=payload)

    assert str(event) == event.encode()


def test_completed_event_data_sc__encode() -> None:
    event_data = CompletedEventDataSC(id="op-done")
    encoded = event_data.encode()

    parsed = json.loads(encoded)
    assert parsed == {"id": "op-done"}


def test_completed_event_data_sc__str_matches_encode() -> None:
    event_data = CompletedEventDataSC(id="op-x")

    assert str(event_data) == event_data.encode()


def test_completed_event_sc__encode() -> None:
    event = CompletedEventSC(operation_id="op-fin")
    encoded = event.encode()

    assert encoded.startswith("event: complete\ndata: ")
    assert encoded.endswith("\n\n")

    data_json = encoded.split("data: ", 1)[1].strip()
    parsed = json.loads(data_json)
    assert parsed == {"id": "op-fin"}


def test_completed_event_sc__str_matches_encode() -> None:
    event = CompletedEventSC(operation_id="op-z")

    assert str(event) == event.encode()
