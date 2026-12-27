from __future__ import annotations

from typing import Generator

import pytest
from django.test import override_settings

from example_project.app.models import Task
from tests.helpers import make_hook_context, make_operation_context
from undine import Entrypoint, Field, MutationType, QueryType, RootType, create_schema
from undine.caching.hooks import ParseCacheHook, RequestCacheHook, ValidationCacheHook, VisibilityCacheHook
from undine.lifecycle.atomic_mutation import AtomicMutationHook
from undine.lifecycle.hooks import HookPriority, LifecycleHook
from undine.lifecycle.managers import (
    BUILTIN_LIFECYCLE_HOOKS,
    ExecutionLifecycleHookManager,
    OperationLifecycleHookManager,
    ParseLifecycleHookManager,
    ValidationLifecycleHookManager,
    register_lifecycle_hook,
)
from undine.persisted_documents.hooks import AutomaticPersistedQueriesHook
from undine.typing import DjangoRequestProtocol


def test_lifecycle_hook__operation_manager() -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_operation(self) -> Generator[None, None, None]:
            call_stack.append("my before")
            yield
            call_stack.append("my after")

    class YourHook(LifecycleHook):
        def on_operation(self) -> Generator[None, None, None]:
            call_stack.append("your before")
            yield
            call_stack.append("your after")

    context = make_hook_context()

    hooks = [MyHook(context=context), YourHook(context=context)]

    with OperationLifecycleHookManager(hooks=hooks):
        call_stack.append("inside")

    assert call_stack == ["my before", "your before", "inside", "your after", "my after"]


def test_lifecycle_hook__operation_manager__hook_not_used() -> None:
    class MyHook(LifecycleHook): ...

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context)]
    manager = OperationLifecycleHookManager(hooks=hooks)

    assert manager.enter_sync(hooks[0]) is None
    assert manager.enter_async(hooks[0]) is None


def test_lifecycle_hook__parse_manager() -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_parse(self) -> Generator[None, None, None]:
            call_stack.append("my before")
            yield
            call_stack.append("my after")

    class YourHook(LifecycleHook):
        def on_parse(self) -> Generator[None, None, None]:
            call_stack.append("your before")
            yield
            call_stack.append("your after")

    context = make_hook_context()

    hooks = [MyHook(context=context), YourHook(context=context)]

    with ParseLifecycleHookManager(hooks=hooks):
        call_stack.append("inside")

    assert call_stack == ["my before", "your before", "inside", "your after", "my after"]


def test_lifecycle_hook__parse_manager__hook_not_used() -> None:
    class MyHook(LifecycleHook): ...

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context)]
    manager = ParseLifecycleHookManager(hooks=hooks)

    assert manager.enter_sync(hooks[0]) is None
    assert manager.enter_async(hooks[0]) is None


def test_lifecycle_hook__validation_manager() -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_validation(self) -> Generator[None, None, None]:
            call_stack.append("my before")
            yield
            call_stack.append("my after")

    class YourHook(LifecycleHook):
        def on_validation(self) -> Generator[None, None, None]:
            call_stack.append("your before")
            yield
            call_stack.append("your after")

    context = make_hook_context()

    hooks = [MyHook(context=context), YourHook(context=context)]

    with ValidationLifecycleHookManager(hooks=hooks):
        call_stack.append("inside")

    assert call_stack == ["my before", "your before", "inside", "your after", "my after"]


def test_lifecycle_hook__validation_manager__hook_not_used() -> None:
    class MyHook(LifecycleHook): ...

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context)]
    manager = ValidationLifecycleHookManager(hooks=hooks)

    assert manager.enter_sync(hooks[0]) is None
    assert manager.enter_async(hooks[0]) is None


def test_lifecycle_hook__execution_manager() -> None:
    call_stack: list[str] = []

    class MyHook(LifecycleHook):
        def on_execution(self) -> Generator[None, None, None]:
            call_stack.append("my before")
            yield
            call_stack.append("my after")

    class YourHook(LifecycleHook):
        def on_execution(self) -> Generator[None, None, None]:
            call_stack.append("your before")
            yield
            call_stack.append("your after")

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context), YourHook(context=context)]

    with ExecutionLifecycleHookManager(hooks=hooks):
        call_stack.append("inside")

    assert call_stack == ["my before", "your before", "inside", "your after", "my after"]


def test_lifecycle_hook__execution_manager__hook_not_used() -> None:
    class MyHook(LifecycleHook): ...

    context = make_hook_context()

    hooks: list[LifecycleHook] = [MyHook(context=context)]
    manager = ExecutionLifecycleHookManager(hooks=hooks)

    assert manager.enter_sync(hooks[0]) is None
    assert manager.enter_async(hooks[0]) is None


@pytest.mark.django_db
def test_lifecycle_hooks__registered_in_priority_order(undine_settings) -> None:
    undine_settings.PARSE_CACHE_MAX_SIZE = 10
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = False

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    class TracingHook(LifecycleHook):
        priority = HookPriority.TRACING

    class CustomHook(LifecycleHook): ...

    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = [CustomHook, TracingHook]

    context = make_operation_context()

    # The order of the setting doesn't matter, and hooks for unused features are left out.
    assert [type(hook) for hook in context.lifecycle_hooks] == [TracingHook, ParseCacheHook, CustomHook]


@pytest.mark.django_db
def test_lifecycle_hooks__built_in_hooks_registered_for_the_features_in_use(undine_settings) -> None:
    undine_settings.PARSE_CACHE_MAX_SIZE = 10
    undine_settings.VALIDATION_CACHE_MAX_SIZE = 10
    undine_settings.VISIBILITY_CACHE_TIMEOUT = 60
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True
    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = []

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @classmethod
        def __is_visible__(cls, request: DjangoRequestProtocol) -> bool:
            return True

    class TaskCreateMutation(MutationType[Task], auto=True): ...

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True, cache_time=10)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    undine_settings.SCHEMA = create_schema(query=Query, mutation=Mutation)

    context = make_operation_context()

    assert [type(hook) for hook in context.lifecycle_hooks] == [
        ParseCacheHook,
        ValidationCacheHook,
        RequestCacheHook,
        VisibilityCacheHook,
        AtomicMutationHook,
        AutomaticPersistedQueriesHook,
    ]


def test_lifecycle_hooks__register_lifecycle_hook__already_registered() -> None:
    before = list(BUILTIN_LIFECYCLE_HOOKS)

    register_lifecycle_hook(AutomaticPersistedQueriesHook)

    assert before == BUILTIN_LIFECYCLE_HOOKS


def test_lifecycle_hooks__registered_hooks_updated_when_django_settings_change(undine_settings) -> None:
    undine_settings.ADDITIONAL_LIFECYCLE_HOOKS = []
    undine_settings.AUTOMATIC_PERSISTED_QUERIES = True

    class Query(RootType):
        @Entrypoint
        def example(self) -> str:
            return "Hello World"

    undine_settings.SCHEMA = create_schema(query=Query)

    context = make_operation_context()

    assert [type(hook) for hook in context.lifecycle_hooks] == [AutomaticPersistedQueriesHook]

    with override_settings(UNDINE={"AUTOMATIC_PERSISTED_QUERIES": False}):
        context = make_operation_context()

        assert [type(hook) for hook in context.lifecycle_hooks] == []
