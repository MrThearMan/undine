from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Literal

from graphql import ExecutionResult, GraphQLError

from undine.exceptions import GraphQLErrorGroup, GraphQLUnexpectedError, GraphQLUnexpectedMultiplePayloadsError
from undine.execution import execute_graphql_with_subscription
from undine.gql.errors import get_error_execution_result
from undine.settings import undine_settings

if TYPE_CHECKING:
    from undine.http.params import GraphQLHttpParams
    from undine.typing import DjangoRequestProtocol

__all__ = [
    "CompletedEventDC",
    "KeepAliveSignalDC",
    "NextEventDC",
    "execute_graphql_sse_dc",
    "result_to_sse_dc",
    "with_keep_alive_dc",
]


async def execute_graphql_sse_dc(
    params: GraphQLHttpParams,
    request: DjangoRequestProtocol,
) -> AsyncIterator[NextEventDC | CompletedEventDC]:
    """Execute a GraphQL operation received through server-sent events in distinct connections mode."""
    result = await execute_graphql_with_subscription(params, request)

    if isinstance(result, ExecutionResult):
        yield NextEventDC(data=result)
        yield CompletedEventDC()
        return

    if not isinstance(result, AsyncIterator):
        payload = get_error_execution_result(GraphQLUnexpectedMultiplePayloadsError())
        yield NextEventDC(data=payload)
        yield CompletedEventDC()
        return

    try:
        async for data in result:
            yield NextEventDC(data=data)

    except GraphQLError as error:
        payload = get_error_execution_result(error)
        yield NextEventDC(data=payload)

    except GraphQLErrorGroup as error:
        payload = get_error_execution_result(error)
        yield NextEventDC(data=payload)

    except Exception as error:  # noqa: BLE001
        payload = get_error_execution_result(GraphQLUnexpectedError(original_error=error))
        yield NextEventDC(data=payload)

    yield CompletedEventDC()


async def result_to_sse_dc(result: ExecutionResult) -> AsyncIterator[NextEventDC | CompletedEventDC]:  # noqa: RUF029
    """Get iterator for a single result received through server-sent events in distinct connections mode."""
    yield NextEventDC(data=result)
    yield CompletedEventDC()


async def with_keep_alive_dc(
    event_stream: AsyncIterator[NextEventDC | CompletedEventDC],
) -> AsyncIterator[NextEventDC | CompletedEventDC | KeepAliveSignalDC]:
    """Wrap an event stream to periodically emit SSE keep-alive comments."""
    interval = undine_settings.SSE_KEEP_ALIVE_INTERVAL
    if not interval:
        async for event in event_stream:
            yield event
        return

    yield KeepAliveSignalDC()

    events = aiter(event_stream)
    next_event = asyncio.ensure_future(anext(events))
    try:
        while True:
            done, _ = await asyncio.wait({next_event}, timeout=interval)
            if not done:
                yield KeepAliveSignalDC()
                continue

            try:
                yield next_event.result()
            except StopAsyncIteration:
                return

            next_event = asyncio.ensure_future(anext(events))

    finally:
        if not next_event.done():
            next_event.cancel()


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class NextEventDC:
    """'Next' event sent in 'distinct connections' mode."""

    event: Literal["next"] = dataclasses.field(init=False, default="next")
    data: ExecutionResult

    def __str__(self) -> str:
        return self.encode()

    def encode(self) -> str:
        data = json.dumps(self.data.formatted, separators=(",", ":"))
        return f"event: {self.event}\ndata: {data}\n\n"


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class CompletedEventDC:
    """'Complete' event sent in 'distinct connections' mode."""

    event: Literal["complete"] = dataclasses.field(init=False, default="complete")
    data: None = dataclasses.field(init=False, default=None)

    def __str__(self) -> str:
        return self.encode()

    def encode(self) -> str:
        # 'data: ' Only to comply with 'EventSource' Web API interface
        return f"event: {self.event}\ndata: \n\n"


@dataclasses.dataclass(frozen=True, slots=True)
class KeepAliveSignalDC:
    """Keep-alive signal (SSE comment) for distinct connections mode."""

    def encode(self) -> str:
        return ":\n\n"
