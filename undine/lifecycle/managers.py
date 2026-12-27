from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager, contextmanager
from functools import cache, wraps
from typing import TYPE_CHECKING, Any, Self

from django.test.signals import setting_changed

from undine.caching.hooks import ParseCacheHook, RequestCacheHook, ValidationCacheHook, VisibilityCacheHook
from undine.lifecycle.atomic_mutation import AtomicMutationHook
from undine.lifecycle.hooks import LifecycleHook, LifecycleHookContext
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable, Generator

    from undine.http.params import GraphQLHttpParams
    from undine.typing import DjangoRequestProtocol

__all__ = [
    "ExecutionLifecycleHookManager",
    "OperationLifecycleHookManager",
    "ParseLifecycleHookManager",
    "ValidationLifecycleHookManager",
    "create_lifecycle_hook_context",
    "register_lifecycle_hook",
]


BUILTIN_LIFECYCLE_HOOKS: list[type[LifecycleHook]] = [
    AtomicMutationHook,
    ParseCacheHook,
    RequestCacheHook,
    ValidationCacheHook,
    VisibilityCacheHook,
]


@cache
def get_enabled_lifecycle_hooks() -> tuple[type[LifecycleHook], ...]:
    hook_classes = [*BUILTIN_LIFECYCLE_HOOKS, *undine_settings.ADDITIONAL_LIFECYCLE_HOOKS]
    enabled_hook_classes = [hook_class for hook_class in hook_classes if hook_class.is_enabled()]
    enabled_hook_classes.sort(key=lambda hook_class: hook_class.priority)
    return tuple(enabled_hook_classes)


def clear_enabled_lifecycle_hooks_cache(*args: Any, **kwargs: Any) -> None:
    get_enabled_lifecycle_hooks.cache_clear()


setting_changed.connect(clear_enabled_lifecycle_hooks_cache)


def register_lifecycle_hook(hook_class: type[LifecycleHook]) -> None:
    """Add a lifecycle hook to the built-in hooks. Used by apps that extend Undine."""
    if hook_class not in BUILTIN_LIFECYCLE_HOOKS:
        BUILTIN_LIFECYCLE_HOOKS.append(hook_class)
    clear_enabled_lifecycle_hooks_cache()


def create_lifecycle_hook_context(params: GraphQLHttpParams, request: DjangoRequestProtocol) -> LifecycleHookContext:
    """Create the context of a GraphQL operation, with the enabled lifecycle hooks."""
    context = LifecycleHookContext.from_graphql_params(params=params, request=request)
    context.lifecycle_hooks = [hook_class(context=context) for hook_class in get_enabled_lifecycle_hooks()]
    return context


class BaseLifecycleHookManager(ExitStack, AsyncExitStack, ABC):
    """Allows executing multiple lifecycle hooks at once."""

    def __init__(self, *, hooks: list[LifecycleHook]) -> None:
        self.hooks = hooks
        super().__init__()

    @abstractmethod
    def enter_sync(self, hook: LifecycleHook) -> Callable[[], Generator[None, None, None]]: ...

    @abstractmethod
    def enter_async(self, hook: LifecycleHook) -> Callable[[], AsyncGenerator[None, None]]: ...

    def __enter__(self) -> Self:
        for hook in self.hooks:
            method = self.enter_sync(hook)
            if method is not None:
                self.enter_context(contextmanager(method)())
        return super().__enter__()

    async def __aenter__(self) -> Self:
        for hook in self.hooks:
            method = self.enter_async(hook)
            if method is not None:
                await self.enter_async_context(asynccontextmanager(method)())
        return await super().__aenter__()


class OperationLifecycleHookManager(BaseLifecycleHookManager):
    """Manager for lifecycle hooks for the whole operation."""

    def enter_sync(self, hook: LifecycleHook) -> Callable[[], Generator[None, None, None]] | None:  # type: ignore[override]
        if hook.__class__.on_operation == LifecycleHook.on_operation:
            return None
        return hook.on_operation

    def enter_async(self, hook: LifecycleHook) -> Callable[[], AsyncGenerator[None, None]] | None:  # type: ignore[override]
        if (
            hook.__class__.on_operation == LifecycleHook.on_operation
            and hook.__class__.on_operation_async == LifecycleHook.on_operation_async
        ):
            return None
        return hook.on_operation_async


class ParseLifecycleHookManager(BaseLifecycleHookManager):
    """Manager for lifecycle hooks in the parse step."""

    def enter_sync(self, hook: LifecycleHook) -> Callable[[], Generator[None, None, None]] | None:  # type: ignore[override]
        if hook.__class__.on_parse == LifecycleHook.on_parse:
            return None
        return hook.on_parse

    def enter_async(self, hook: LifecycleHook) -> Callable[[], AsyncGenerator[None, None]] | None:  # type: ignore[override]
        if (
            hook.__class__.on_parse == LifecycleHook.on_parse
            and hook.__class__.on_parse_async == LifecycleHook.on_parse_async
        ):
            return None
        return hook.on_parse_async


class ValidationLifecycleHookManager(BaseLifecycleHookManager):
    """Manager for lifecycle hooks in the validation step."""

    def enter_sync(self, hook: LifecycleHook) -> Callable[[], Generator[None, None, None]] | None:  # type: ignore[override]
        if hook.__class__.on_validation == LifecycleHook.on_validation:
            return None
        return hook.on_validation

    def enter_async(self, hook: LifecycleHook) -> Callable[[], AsyncGenerator[None, None]] | None:  # type: ignore[override]
        if (
            hook.__class__.on_validation == LifecycleHook.on_validation
            and hook.__class__.on_validation_async == LifecycleHook.on_validation_async
        ):
            return None
        return hook.on_validation_async


class ExecutionLifecycleHookManager(BaseLifecycleHookManager):
    """Manager for lifecycle hooks in the execution step."""

    def enter_sync(self, hook: LifecycleHook) -> Callable[[], Generator[None, None, None]] | None:  # type: ignore[override]
        if hook.__class__.on_execution == LifecycleHook.on_execution:
            return None
        return hook.on_execution

    def enter_async(self, hook: LifecycleHook) -> Callable[[], AsyncGenerator[None, None]] | None:  # type: ignore[override]
        if (
            hook.__class__.on_execution == LifecycleHook.on_execution
            and hook.__class__.on_execution_async == LifecycleHook.on_execution_async
        ):
            return None
        return hook.on_execution_async


def with_lifecycle_hooks_manager[T](
    manager: type[BaseLifecycleHookManager],
) -> Callable[[Callable[[LifecycleHookContext], T]], Callable[[LifecycleHookContext], T]]:
    def decorator(func: Callable[[LifecycleHookContext], T]) -> Callable[[LifecycleHookContext], T]:
        @wraps(func)
        def wrapper(context: LifecycleHookContext) -> T:
            with manager(hooks=context.lifecycle_hooks):
                return func(context)

        return wrapper

    return decorator


with_operation_lifecycle_hooks_manager = with_lifecycle_hooks_manager(OperationLifecycleHookManager)


with_parse_lifecycle_hooks_manager = with_lifecycle_hooks_manager(ParseLifecycleHookManager)


with_validation_lifecycle_hooks_manager = with_lifecycle_hooks_manager(ValidationLifecycleHookManager)


with_execution_lifecycle_hooks_manager = with_lifecycle_hooks_manager(ExecutionLifecycleHookManager)


def with_lifecycle_hooks_manager_async[T](
    manager: type[BaseLifecycleHookManager],
) -> Callable[[Callable[[LifecycleHookContext], Awaitable[T]]], Callable[[LifecycleHookContext], Awaitable[T]]]:
    def decorator(
        func: Callable[[LifecycleHookContext], Awaitable[T]],
    ) -> Callable[[LifecycleHookContext], Awaitable[T]]:
        @wraps(func)
        async def wrapper(context: LifecycleHookContext) -> T:
            async with manager(hooks=context.lifecycle_hooks):
                return await func(context)

        return wrapper

    return decorator


with_operation_lifecycle_hooks_manager_async = with_lifecycle_hooks_manager_async(OperationLifecycleHookManager)


with_parse_lifecycle_hooks_manager_async = with_lifecycle_hooks_manager_async(ParseLifecycleHookManager)


with_validation_lifecycle_hooks_manager_async = with_lifecycle_hooks_manager_async(ValidationLifecycleHookManager)


with_execution_lifecycle_hooks_manager_async = with_lifecycle_hooks_manager_async(ExecutionLifecycleHookManager)
