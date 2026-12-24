from __future__ import annotations

from typing import AsyncGenerator, AsyncIterable, AsyncIterator, Self

import pytest
from graphql import FormattedExecutionResult, GraphQLFormattedError

from undine import Entrypoint, GQLInfo, RootType, create_schema
from undine.exceptions import GraphQLPermissionError


@pytest.mark.django_db(transaction=True)
async def test_function_subscription__async_generator(graphql, undine_settings) -> None:
    undine_settings.ASYNC = True

    class Query(RootType):
        @Entrypoint
        def test(self) -> str:
            return "Hello, World!"

    class Subscription(RootType):
        @Entrypoint
        async def countdown(self, info: GQLInfo) -> AsyncGenerator[int, None]:
            for i in range(2, 0, -1):
                yield i

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    query = "subscription { countdown }"

    responses = [response.json async for response in graphql.over_websocket(query)]

    assert responses == [
        FormattedExecutionResult(data={"countdown": 2}),
        FormattedExecutionResult(data={"countdown": 1}),
    ]


@pytest.mark.django_db(transaction=True)
async def test_function_subscription__async_iterator(graphql, undine_settings) -> None:
    undine_settings.ASYNC = True

    class ExampleIterator:
        def __init__(self) -> None:
            self.values = [2, 1]
            self.index = 0

        def __aiter__(self) -> Self:
            return self

        async def __anext__(self) -> int:
            if self.index >= len(self.values):
                raise StopAsyncIteration
            value = self.values[self.index]
            self.index += 1
            return value

    class Query(RootType):
        @Entrypoint
        def test(self) -> str:
            return "Hello, World!"

    class Subscription(RootType):
        @Entrypoint
        async def countdown(self) -> AsyncIterator[int]:
            return ExampleIterator()

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    query = "subscription { countdown }"

    responses = [response.json async for response in graphql.over_websocket(query)]

    assert responses == [
        FormattedExecutionResult(data={"countdown": 2}),
        FormattedExecutionResult(data={"countdown": 1}),
    ]


@pytest.mark.django_db(transaction=True)
async def test_function_subscription__async_iterable(graphql, undine_settings) -> None:
    undine_settings.ASYNC = True

    class ExampleIterable:
        def __aiter__(self) -> AsyncIterator[int]:
            return self.gen()

        async def gen(self) -> AsyncGenerator[int, None]:
            for i in range(2, 0, -1):
                yield i

    class Query(RootType):
        @Entrypoint
        def test(self) -> str:
            return "Hello, World!"

    class Subscription(RootType):
        @Entrypoint
        async def countdown(self) -> AsyncIterable[int]:
            return ExampleIterable()

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    query = "subscription { countdown }"

    responses = [response.json async for response in graphql.over_websocket(query)]

    assert responses == [
        FormattedExecutionResult(data={"countdown": 2}),
        FormattedExecutionResult(data={"countdown": 1}),
    ]


@pytest.mark.django_db(transaction=True)
async def test_function_subscription__info_param_only(graphql, undine_settings) -> None:
    undine_settings.ASYNC = True

    class Query(RootType):
        @Entrypoint
        def test(self) -> str:
            return "Hello, World!"

    class Subscription(RootType):
        @Entrypoint
        @staticmethod
        async def field_name(info: GQLInfo) -> AsyncGenerator[str, None]:
            yield info.field_name

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    query = "subscription { fieldName }"

    responses = [response.json async for response in graphql.over_websocket(query)]

    assert responses == [FormattedExecutionResult(data={"fieldName": "fieldName"})]


@pytest.mark.django_db(transaction=True)
async def test_function_subscription__async_permissions(graphql, undine_settings) -> None:
    undine_settings.ASYNC = True

    class Query(RootType):
        @Entrypoint
        def test(self) -> str:
            return "Hello, World!"

    class Subscription(RootType):
        @Entrypoint
        async def countdown(self) -> AsyncGenerator[int, None]:
            for i in range(2, 0, -1):
                yield i

        @countdown.permissions
        async def countdown_permissions(self, info: GQLInfo, value: int) -> None:
            if value == 1:
                raise GraphQLPermissionError

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    query = "subscription { countdown }"

    responses = [response.json async for response in graphql.over_websocket(query)]

    assert responses == [
        FormattedExecutionResult(data={"countdown": 2}),
        FormattedExecutionResult(
            data=None,
            errors=[
                GraphQLFormattedError(
                    message="Permission denied.",
                    path=["countdown"],
                    extensions={"error_code": "PERMISSION_DENIED", "status_code": 403},
                ),
            ],
        ),
    ]
