from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest
from graphql import ExecutionResult, GraphQLError

from tests.test_transport.test_sse.helpers import collect
from undine.exceptions import GraphQLErrorGroup
from undine.transport.sse.distinct_connections import (
    CompletedEventDC,
    KeepAliveSignalDC,
    NextEventDC,
    execute_graphql_sse_dc,
    result_to_sse_dc,
    with_keep_alive_dc,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
]


async def test_execute_graphql_sse_dc__execution_result() -> None:
    result = ExecutionResult(data={"test": "value"})

    with patch(
        "undine.transport.sse.distinct_connections.execute_graphql_with_subscription",
        return_value=result,
    ):
        items = await collect(execute_graphql_sse_dc(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 2
    assert isinstance(items[0], NextEventDC)
    assert items[0].data == result
    assert isinstance(items[1], CompletedEventDC)


async def test_execute_graphql_sse_dc__not_async_iterator() -> None:
    with patch(
        "undine.transport.sse.distinct_connections.execute_graphql_with_subscription",
        return_value="unexpected",
    ):
        items = await collect(execute_graphql_sse_dc(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 2
    assert isinstance(items[0], NextEventDC)
    assert items[0].data.errors is not None
    assert isinstance(items[1], CompletedEventDC)


async def test_execute_graphql_sse_dc__async_iterator__graphql_error() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        msg = "stream error"
        raise GraphQLError(msg)

    with patch(
        "undine.transport.sse.distinct_connections.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_dc(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventDC)
    assert items[1].data.errors is not None
    assert isinstance(items[2], CompletedEventDC)


async def test_execute_graphql_sse_dc__async_iterator__graphql_error_group() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        raise GraphQLErrorGroup([GraphQLError("e1"), GraphQLError("e2")])

    with patch(
        "undine.transport.sse.distinct_connections.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_dc(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventDC)
    assert items[1].data.errors is not None
    assert isinstance(items[2], CompletedEventDC)


async def test_execute_graphql_sse_dc__async_iterator__generic_exception() -> None:
    async def fake_stream() -> AsyncIterator[ExecutionResult]:  # noqa: RUF029
        yield ExecutionResult(data={"a": 1})
        msg = "unexpected"
        raise RuntimeError(msg)

    with patch(
        "undine.transport.sse.distinct_connections.execute_graphql_with_subscription",
        return_value=fake_stream(),
    ):
        items = await collect(execute_graphql_sse_dc(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[1], NextEventDC)
    assert items[1].data.errors is not None
    assert isinstance(items[2], CompletedEventDC)


async def test_result_to_sse_dc() -> None:
    result = ExecutionResult(data={"test": "value"})
    items = await collect(result_to_sse_dc(result))

    assert len(items) == 2
    assert isinstance(items[0], NextEventDC)
    assert items[0].data == result
    assert isinstance(items[1], CompletedEventDC)


async def test_with_keep_alive_dc__no_interval(undine_settings) -> None:
    undine_settings.SSE_KEEP_ALIVE_INTERVAL = 0

    async def source() -> AsyncIterator[NextEventDC | CompletedEventDC]:  # noqa: RUF029
        yield NextEventDC(data=ExecutionResult(data={}))
        yield CompletedEventDC()

    items = await collect(with_keep_alive_dc(source()))

    assert all(not isinstance(item, KeepAliveSignalDC) for item in items)
    assert len(items) == 2


async def test_with_keep_alive_dc__with_interval(undine_settings) -> None:
    undine_settings.SSE_KEEP_ALIVE_INTERVAL = 60

    async def source() -> AsyncIterator[NextEventDC | CompletedEventDC]:  # noqa: RUF029
        yield NextEventDC(data=ExecutionResult(data={}))
        yield CompletedEventDC()

    items = await collect(with_keep_alive_dc(source()))

    assert isinstance(items[0], KeepAliveSignalDC)
    assert isinstance(items[1], NextEventDC)
    assert isinstance(items[2], CompletedEventDC)


async def test_with_keep_alive_dc__cancel_on_close(undine_settings) -> None:
    undine_settings.SSE_KEEP_ALIVE_INTERVAL = 60  # Long, ensures next_event is pending

    async def source() -> AsyncIterator[NextEventDC | CompletedEventDC]:
        await asyncio.sleep(100)  # Never completes in test
        yield CompletedEventDC()

    gen = with_keep_alive_dc(source())
    first = await anext(gen)
    assert isinstance(first, KeepAliveSignalDC)  # initial keep-alive

    # Close generator while next_event is still pending, triggers finally: next_event.cancel()
    await gen.aclose()


async def test_with_keep_alive_dc__cancel_inside_try(undine_settings) -> None:
    """Line 99: cancel next_event in finally when closed while inside the try block."""
    undine_settings.SSE_KEEP_ALIVE_INTERVAL = 0.001  # 1ms, fires quickly

    async def source() -> AsyncIterator[NextEventDC | CompletedEventDC]:
        yield CompletedEventDC()
        await asyncio.sleep(100)  # Block after first event

    gen = with_keep_alive_dc(source())

    # 1. Initial keep-alive (before try block)
    first = await anext(gen)
    assert isinstance(first, KeepAliveSignalDC)

    # 2. Enter try block; next_event fires (source yields complete event)
    second = await anext(gen)
    assert isinstance(second, CompletedEventDC)

    # 3. New next_event pending (source is sleeping 100s), timeout fires → yields keep-alive.
    #    Generator suspended inside try block at line 89 (yield KeepAliveSignalDC()).
    third = await anext(gen)
    assert isinstance(third, KeepAliveSignalDC)

    # 4. Close while inside try block with pending next_event → finally: next_event.cancel() (line 99).
    await gen.aclose()


async def test_with_keep_alive_dc__heartbeat_on_timeout(undine_settings) -> None:
    undine_settings.SSE_KEEP_ALIVE_INTERVAL = 0.01  # 10ms

    event = asyncio.Event()

    async def source() -> AsyncIterator[NextEventDC | CompletedEventDC]:
        await event.wait()
        yield CompletedEventDC()

    async def drive() -> list:
        results = []
        async for item in with_keep_alive_dc(source()):
            results.append(item)
            if isinstance(item, KeepAliveSignalDC) and len(results) >= 2:
                event.set()
        return results

    items = await asyncio.wait_for(drive(), timeout=5)

    heartbeats = [i for i in items if isinstance(i, KeepAliveSignalDC)]
    assert len(heartbeats) >= 2


def test_next_event_dc__encode() -> None:
    payload = ExecutionResult(data={"hello": "world"})
    event = NextEventDC(data=payload)
    encoded = event.encode()

    assert encoded == 'event: next\ndata: {"data":{"hello":"world"}}\n\n'


def test_next_event_dc__str_matches_encode() -> None:
    payload = ExecutionResult(data={"value": 42})
    event = NextEventDC(data=payload)

    assert str(event) == event.encode()


def test_next_event_dc__encode_with_errors() -> None:
    payload = ExecutionResult(
        data=None,
        errors=[GraphQLError(message="something went wrong")],
    )
    event = NextEventDC(data=payload)
    encoded = event.encode()

    parsed_data = json.loads(encoded.split("data: ", 1)[1].strip())
    assert parsed_data["data"] is None
    assert parsed_data["errors"][0]["message"] == "something went wrong"


def test_completed_event_dc__encode() -> None:
    event = CompletedEventDC()
    encoded = event.encode()

    assert encoded == "event: complete\ndata: \n\n"


def test_completed_event_dc__str_matches_encode() -> None:
    event = CompletedEventDC()

    assert str(event) == event.encode()


def test_keep_alive_signal_dc__encode() -> None:
    signal = KeepAliveSignalDC()
    encoded = signal.encode()

    assert encoded == ":\n\n"
