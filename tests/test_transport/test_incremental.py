from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest
from graphql import ExecutionResult, GraphQLError
from graphql.execution import (
    CompletedResult,
    ExperimentalIncrementalExecutionResults,
    IncrementalDeferResult,
    InitialIncrementalExecutionResult,
    SubsequentIncrementalExecutionResult,
)

from tests.test_transport.helpers import (
    MockIncrementalDeferResult,
    MockInitialIncrementalExecutionResult,
    MockSubsequentIncrementalExecutionResult,
)
from undine.transport.incremental import (
    IncrementalDeliveryComplete,
    IncrementalDeliveryHeartbeat,
    IncrementalDeliveryResponse,
    execute_graphql_incremental,
    result_to_incremental_response,
    with_incremental_stream_heartbeat,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
]


async def collect(gen: AsyncIterator) -> list:
    return [item async for item in gen]


async def test_execute_graphql_incremental__execution_result(undine_settings) -> None:
    result = ExecutionResult(data={"test": "value"})

    path = "undine.transport.incremental.execute_graphql_http_async"
    with patch(path, return_value=result):
        items = await collect(execute_graphql_incremental(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 2
    assert isinstance(items[0], IncrementalDeliveryResponse)
    assert items[0].result is result
    assert isinstance(items[1], IncrementalDeliveryComplete)

    # A non-incremental result is delivered as a single part which is also the last one,
    # so no empty 'pending' key is added to it.
    assert items[0].encode() == (
        "\r\n--graphql\r\nContent-Type: application/json; charset=utf-8\r\n\r\n"
        '{"data":{"test":"value"},"hasNext":false}'
    )


async def test_execute_graphql_incremental__incremental_results(undine_settings) -> None:
    initial = InitialIncrementalExecutionResult(data={"a": 1}, pending=[], has_next=True)
    completed = CompletedResult(id="0")
    incremental = IncrementalDeferResult(data={"b": 2}, id="0")
    subsequent = SubsequentIncrementalExecutionResult(
        has_next=False,
        completed=[completed],
        incremental=[incremental],
    )

    async def fake_subsequent() -> AsyncIterator[SubsequentIncrementalExecutionResult]:  # noqa: RUF029
        yield subsequent

    incremental_results = ExperimentalIncrementalExecutionResults(
        initial_result=initial,
        subsequent_results=fake_subsequent(),
    )

    path = "undine.transport.incremental.execute_graphql_http_async"
    with patch(path, return_value=incremental_results):
        items = await collect(execute_graphql_incremental(params=None, request=None))  # type: ignore[arg-type]

    assert len(items) == 3
    assert isinstance(items[0], IncrementalDeliveryResponse)
    assert items[0].result is initial
    assert isinstance(items[1], IncrementalDeliveryResponse)
    assert items[1].result is subsequent
    assert isinstance(items[2], IncrementalDeliveryComplete)


async def test_result_to_incremental_response() -> None:
    result = ExecutionResult(data={"test": "value"}, errors=[GraphQLError("boom")])
    items = await collect(result_to_incremental_response(result))

    assert len(items) == 2
    assert isinstance(items[0], IncrementalDeliveryResponse)
    assert items[0].result is result
    assert isinstance(items[1], IncrementalDeliveryComplete)

    # The errors hook has been run on the result errors.
    assert result.errors[0].extensions == {"status_code": 400}


async def test_with_incremental_stream_heartbeat__no_interval(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 0

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:  # noqa: RUF029
        yield IncrementalDeliveryResponse(result=InitialIncrementalExecutionResult(data={}, pending=[], has_next=False))
        yield IncrementalDeliveryComplete()

    items = await collect(with_incremental_stream_heartbeat(source()))

    assert all(not isinstance(item, IncrementalDeliveryHeartbeat) for item in items)
    assert len(items) == 2


async def test_with_incremental_stream_heartbeat__with_interval(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 60

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:  # noqa: RUF029
        yield IncrementalDeliveryResponse(result=InitialIncrementalExecutionResult(data={}, pending=[], has_next=False))
        yield IncrementalDeliveryComplete()

    items = await collect(with_incremental_stream_heartbeat(source()))

    assert len(items) == 2
    assert isinstance(items[0], IncrementalDeliveryResponse)
    assert isinstance(items[1], IncrementalDeliveryComplete)


async def test_with_incremental_stream_heartbeat__not_sent_before_initial_payload(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 0.01

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:
        await asyncio.sleep(0.1)
        yield IncrementalDeliveryResponse(result=InitialIncrementalExecutionResult(data={}, pending=[], has_next=False))
        yield IncrementalDeliveryComplete()

    items = await asyncio.wait_for(collect(with_incremental_stream_heartbeat(source())), timeout=5)

    # Clients expect the first part of the response to be the initial payload,
    # so heartbeats must not be sent before it, even if it takes longer than the interval.
    assert len(items) == 2
    assert isinstance(items[0], IncrementalDeliveryResponse)
    assert isinstance(items[1], IncrementalDeliveryComplete)


async def test_with_incremental_stream_heartbeat__cancel_on_close(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 0.001

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:
        yield IncrementalDeliveryResponse(result=InitialIncrementalExecutionResult(data={}, pending=[], has_next=True))
        await asyncio.sleep(100)
        yield IncrementalDeliveryComplete()

    gen = with_incremental_stream_heartbeat(source())

    first = await anext(gen)
    assert isinstance(first, IncrementalDeliveryResponse)

    second = await anext(gen)
    assert isinstance(second, IncrementalDeliveryHeartbeat)

    await gen.aclose()


async def test_with_incremental_stream_heartbeat__cancel_inside_try(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 0.001

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:
        yield IncrementalDeliveryComplete()
        await asyncio.sleep(100)

    gen = with_incremental_stream_heartbeat(source())

    first = await anext(gen)
    assert isinstance(first, IncrementalDeliveryComplete)

    second = await anext(gen)
    assert isinstance(second, IncrementalDeliveryHeartbeat)

    await gen.aclose()


async def test_with_incremental_stream_heartbeat__heartbeat_on_timeout(undine_settings) -> None:
    undine_settings.INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL = 0.01

    event = asyncio.Event()

    async def source() -> AsyncIterator[IncrementalDeliveryResponse | IncrementalDeliveryComplete]:
        yield IncrementalDeliveryResponse(result=InitialIncrementalExecutionResult(data={}, pending=[], has_next=True))
        await event.wait()
        yield IncrementalDeliveryComplete()

    async def drive() -> list:
        results = []
        async for item in with_incremental_stream_heartbeat(source()):
            results.append(item)
            if isinstance(item, IncrementalDeliveryHeartbeat) and len(results) >= 3:
                event.set()
        return results

    items = await asyncio.wait_for(drive(), timeout=5)

    heartbeats = [i for i in items if isinstance(i, IncrementalDeliveryHeartbeat)]
    assert len(heartbeats) >= 2


def test_incremental_http_response__initial__encode() -> None:
    initial_result = MockInitialIncrementalExecutionResult(data={"count": 1})
    response = IncrementalDeliveryResponse(result=initial_result)
    encoded = response.encode()

    assert encoded == (
        "\r\n"
        "--graphql\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        "\r\n"
        '{"data":{"count":1},"pending":[],"hasNext":false}'
    )


def test_incremental_http_response__execution_result__encode() -> None:
    response = IncrementalDeliveryResponse(result=ExecutionResult(data={"count": 1}))
    encoded = response.encode()

    # A non-incremental result is both the first and the last part of the response,
    # so 'hasNext' is added to it, but no empty 'pending' key.
    assert encoded == (
        '\r\n--graphql\r\nContent-Type: application/json; charset=utf-8\r\n\r\n{"data":{"count":1},"hasNext":false}'
    )


def test_incremental_http_response__subsequent__encode() -> None:
    defer_result = MockIncrementalDeferResult(data={"count": 1}, id="1")
    initial_result = MockSubsequentIncrementalExecutionResult(incremental=[defer_result])
    response = IncrementalDeliveryResponse(result=initial_result)
    encoded = response.encode()

    assert encoded == (
        "\r\n"
        "--graphql\r\n"
        "Content-Type: application/json; charset=utf-8\r\n"
        "\r\n"
        '{"hasNext":false,"incremental":[{"data":{"count":1},"id":"1"}]}'
    )


def test_incremental_http_complete__encode() -> None:
    response = IncrementalDeliveryComplete()
    encoded = response.encode()

    assert encoded == "\r\n--graphql--\r\n"


def test_incremental_http_heartbeat__encode() -> None:
    response = IncrementalDeliveryHeartbeat()
    encoded = response.encode()

    assert encoded == "\r\n--graphql\r\nContent-Type: application/json; charset=utf-8\r\n\r\n{}"
