from __future__ import annotations

from typing import Any, AsyncGenerator, AsyncIterator, Generator

import pytest
from graphql import GraphQLFieldResolver

from tests.helpers import MockRequest, make_hook_context, mock_gql_info
from undine import Entrypoint, GQLInfo, RootType, create_schema
from undine.execution import _get_middleware_manager, execute_graphql_with_subscription  # noqa: PLC2701
from undine.http.params import GraphQLHttpParams
from undine.lifecycle.hooks import LifecycleHook


def test_lifecycle_hook__base_default_sync_generators() -> None:
    context = make_hook_context()
    hook = LifecycleHook(context=context)

    list(hook.on_operation())
    list(hook.on_parse())
    list(hook.on_validation())
    list(hook.on_execution())


def test_lifecycle_hook__base_default_resolve() -> None:
    context = make_hook_context()
    hook = LifecycleHook(context=context)

    result = hook.resolve(lambda _r, _i: "value", None, mock_gql_info())
    assert result == "value"


def test_lifecycle_hook__resolver() -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def resolve(self, resolver: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
            call_stack.append("my before")
            result = resolver(root, info, **kwargs)
            call_stack.append("my after")
            return result

    class YourHook(LifecycleHook):
        def resolve(self, resolver: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
            call_stack.append("your before")
            result = resolver(root, info, **kwargs)
            call_stack.append("your after")
            return result

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context), YourHook(context=context)]

    manager = _get_middleware_manager(hooks)

    def resolver_func(root, info, **kwargs):
        call_stack.append("inside")

    field_resolver = manager.get_field_resolver(field_resolver=resolver_func)

    field_resolver(root=None, info=mock_gql_info())

    assert call_stack == ["my before", "your before", "inside", "your after", "my after"]


def test_lifecycle_hook__field_resolver__hook_not_used() -> None:
    class MyHook(LifecycleHook): ...

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context)]
    assert _get_middleware_manager(hooks) is None


def test_lifecycle_hook__request(graphql, undine_settings) -> None:
    undine_settings.GRAPHQL_PATH = "graphql/sync/"

    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_operation(self) -> Generator[None, None, None]:
            call_stack.append("before operation")
            yield
            call_stack.append("after operation")

        def on_parse(self) -> Generator[None, None, None]:
            call_stack.append("before parse")
            yield
            call_stack.append("after parse")

        def on_validation(self) -> Generator[None, None, None]:
            call_stack.append("before validation")
            yield
            call_stack.append("after validation")

        def on_execution(self) -> Generator[None, None, None]:
            call_stack.append("before execution")
            yield
            call_stack.append("after execution")

        def resolve(self, resolve: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
            call_stack.append("before resolver")
            result = resolve(root, info, **kwargs)
            call_stack.append("after resolver")
            return result

    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [MyHook]

    class Query(RootType):
        @Entrypoint
        def example(self, info: GQLInfo) -> str:
            call_stack.append("in entrypoint")
            return "Hello World"

    undine_settings.SCHEMA = create_schema(query=Query)

    result = graphql("query { example }")

    assert result.has_errors is False, result.errors
    assert result.data == {"example": "Hello World"}

    assert call_stack == [
        "before operation",
        "before parse",
        "after parse",
        "before validation",
        "after validation",
        "before execution",
        "before resolver",
        "in entrypoint",
        "after resolver",
        "after execution",
        "after operation",
    ]


@pytest.mark.django_db(transaction=True)
async def test_lifecycle_hook__request__async(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        async def on_operation_async(self) -> AsyncGenerator[None, None]:
            call_stack.append("before operation")
            yield
            call_stack.append("after operation")

        async def on_parse_async(self) -> AsyncGenerator[None, None]:
            call_stack.append("before parse")
            yield
            call_stack.append("after parse")

        async def on_validation_async(self) -> AsyncGenerator[None, None]:
            call_stack.append("before validation")
            yield
            call_stack.append("after validation")

        async def on_execution_async(self) -> AsyncGenerator[None, None]:
            call_stack.append("before execution")
            yield
            call_stack.append("after execution")

        def resolve(self, resolve: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
            call_stack.append("before resolver")
            result = resolve(root, info, **kwargs)
            call_stack.append("after resolver")
            return result

    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [MyHook]

    class Query(RootType):
        @Entrypoint
        def example(self, info: GQLInfo) -> str:
            call_stack.append("in entrypoint")
            return "Hello World"

    undine_settings.SCHEMA = create_schema(query=Query)

    result = await graphql_async("query { example }")

    assert result.has_errors is False, result.errors
    assert result.data == {"example": "Hello World"}

    assert call_stack == [
        "before operation",
        "before parse",
        "after parse",
        "before validation",
        "after validation",
        "before execution",
        "before resolver",
        "in entrypoint",
        "after resolver",
        "after execution",
        "after operation",
    ]


@pytest.mark.django_db(transaction=True)
async def test_lifecycle_hook__request__async__using_sync_methods(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_operation(self) -> Generator[None, None]:
            call_stack.append("before operation")
            yield
            call_stack.append("after operation")

        def on_parse(self) -> Generator[None, None]:
            call_stack.append("before parse")
            yield
            call_stack.append("after parse")

        def on_validation(self) -> Generator[None, None]:
            call_stack.append("before validation")
            yield
            call_stack.append("after validation")

        def on_execution(self) -> Generator[None, None]:
            call_stack.append("before execution")
            yield
            call_stack.append("after execution")

        def resolve(self, resolve: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
            call_stack.append("before resolver")
            result = resolve(root, info, **kwargs)
            call_stack.append("after resolver")
            return result

    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [MyHook]

    class Query(RootType):
        @Entrypoint
        def example(self, info: GQLInfo) -> str:
            call_stack.append("in entrypoint")
            return "Hello World"

    undine_settings.SCHEMA = create_schema(query=Query)

    result = await graphql_async("query { example }")

    assert result.has_errors is False, result.errors
    assert result.data == {"example": "Hello World"}

    assert call_stack == [
        "before operation",
        "before parse",
        "after parse",
        "before validation",
        "after validation",
        "before execution",
        "before resolver",
        "in entrypoint",
        "after resolver",
        "after execution",
        "after operation",
    ]


async def test_lifecycle_hook__subscription__execution_hooks_close_before_each_result(undine_settings) -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_execution(self) -> Generator[None, None]:
            call_stack.append("before execution")
            yield
            call_stack.append("after execution")

    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [MyHook]

    class Query(RootType):
        @Entrypoint
        def example(self) -> str:
            return "Hello World"

    class Subscription(RootType):
        @Entrypoint
        async def countdown(self) -> AsyncGenerator[int, None]:
            for value in range(2, 0, -1):
                yield value

    undine_settings.SCHEMA = create_schema(query=Query, subscription=Subscription)

    params = GraphQLHttpParams(
        document="subscription { countdown }",
        variables={},
        operation_name=None,
        extensions={},
    )
    stream = await execute_graphql_with_subscription(params, MockRequest(method="WEBSOCKET"))
    assert isinstance(stream, AsyncIterator), f"{stream=}"

    results: list[dict[str, Any] | None] = []

    async for result in stream:
        call_stack.append(f"delivered {result.data}")
        results.append(result.data)

    assert results == [{"countdown": 2}, {"countdown": 1}]

    # Delivering a result to the client is not part of the execution step.
    assert call_stack == [
        "before execution",
        "after execution",
        "delivered {'countdown': 2}",
        "before execution",
        "after execution",
        "delivered {'countdown': 1}",
        "before execution",
        "after execution",
    ]
