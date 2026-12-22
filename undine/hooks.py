from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import time
from typing import TYPE_CHECKING, Any, ClassVar, Self

from django.core.cache import caches
from django.db import transaction  # noqa: ICN003
from django.utils.connection import ConnectionProxy
from graphql import ExecutionResult, OperationType

from undine.caching.document_cache import ParseCache, ValidationCache
from undine.caching.request_cache import RequestCacheCalculator
from undine.core.reflection import delegate_to_subgenerator
from undine.exceptions import GraphQLAsyncAtomicMutationNotSupportedError
from undine.gql.document import get_fragment_definitions, get_operation_definition, is_atomic_mutation
from undine.hook_managers import get_enabled_lifecycle_hooks
from undine.settings import undine_settings
from undine.typing import CacheKeyData, ParseCacheKey, ResultCacheData, ValidationCacheKey, VisibilityCacheData
from undine.validation.rules import get_validation_rules
from undine.visibility.validation_rule import VisibilityRule

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

    from django.contrib.auth.models import AbstractUser, AnonymousUser
    from django.core.cache import BaseCache
    from graphql import ASTValidationRule, DocumentNode, GraphQLError, GraphQLFieldResolver
    from graphql.pyutils import AwaitableOrValue

    from undine.caching.request_cache import CacheControlResults
    from undine.http.params import GraphQLHttpParams
    from undine.typing import DjangoRequestProtocol, GQLInfo, GraphQLResult, GraphQLStream

__all__ = [
    "HookPriority",
    "LifecycleHook",
    "LifecycleHookContext",
]


class HookPriority(enum.IntEnum):
    """
    Priorities of the built-in lifecycle hooks.

    A hook with a lower priority runs before a hook with a higher priority,
    and finishes after it. Think of it as wrapping the hooks with a higher priority.

    Use these values to place a custom hook relative to a built-in one,
    e.g. `priority = HookPriority.RESPONSE_CACHE - 10`.
    """

    TRACING = 100
    PARSE_CACHE = 200
    VALIDATION_CACHE = 300
    RESPONSE_CACHE = 400
    VISIBILITY_CACHE = 500
    ATOMIC_MUTATION = 600
    PERSISTED_QUERIES = 700
    DEFAULT = 1000


@dataclasses.dataclass(kw_only=True)
class LifecycleHookContext:
    """Context passed to a lifecycle hook."""

    source: str
    """Source GraphQL document string."""

    document: DocumentNode | None
    """Parsed GraphQL document AST. Available after parsing is complete."""

    validation_errors: list[GraphQLError] | None = None
    """Errors found when validating the GraphQL document. Available after validation is complete."""

    variables: dict[str, Any]
    """Variables passed to the GraphQL operation."""

    operation_name: str | None
    """Name of the GraphQL operation."""

    extensions: dict[str, Any]
    """GraphQL operation extensions received from the client."""

    request: DjangoRequestProtocol
    """Django request during which the GraphQL request is being executed."""

    result: AwaitableOrValue[GraphQLResult | GraphQLStream] | None
    """Execution result of the GraphQL operation. Adding a result here will cause an early exit."""

    lifecycle_hooks: list[LifecycleHook] = dataclasses.field(init=False)
    """Lifecycle hooks for this operation."""

    def __post_init__(self) -> None:
        self.lifecycle_hooks = [hook_class(context=self) for hook_class in get_enabled_lifecycle_hooks()]

    @classmethod
    def from_graphql_params(cls, params: GraphQLHttpParams, request: DjangoRequestProtocol) -> Self:
        return cls(
            source=params.document,
            document=None,
            variables=params.variables,
            operation_name=params.operation_name,
            extensions=params.extensions,
            request=request,
            result=None,
        )


class LifecycleHook:
    """
    Base class for lifecycle hooks.

    Override methods to hook into the lifecycle of the GraphQL execution.
    Only overridden methods will be used.
    """

    priority: ClassVar[int] = HookPriority.DEFAULT
    """Determines when this hook runs relative to the other hooks. See `HookPriority`."""

    @classmethod
    def is_enabled(cls) -> bool:
        """Should this hook be used for the operations of the current schema?"""
        return True

    def __init__(self, context: LifecycleHookContext) -> None:
        """
        Initialize a hook to use for an operation.

        :param context: The context for the hook.
        """
        self.context = context
        """Information on the GraphQL operation is being executed."""

    # Sync hooks.
    # Anything before the yield statement will be executed before the hooking point.
    # Anything after the yield statement will be executed after the hooking point.

    def on_operation(self) -> Generator[None, None, None]:
        """Hooking point that encompasses the entire GraphQL operation (parsing, validation, and execution)."""
        yield

    def on_parse(self) -> Generator[None, None, None]:
        """Hooking point that encompasses the parsing of the GraphQL document into an AST."""
        yield

    def on_validation(self) -> Generator[None, None, None]:
        """Hooking point that encompasses the GraphQL AST validation."""
        yield

    def on_execution(self) -> Generator[None, None, None]:
        """Hooking point that encompasses the execution of the GraphQL AST against the GraphQL schema."""
        yield

    # Resolver hook must be named 'resolve' to be compatible with 'MiddlewareManager'.
    # Should always call the resolver with the arguments as shown below.
    def resolve(self, resolver: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:
        """Hooking point that encompasses the resolution of each GraphQL field."""
        return resolver(root, info, **kwargs)

    # Async versions delegate to the sync versions by default

    async def on_operation_async(self) -> AsyncGenerator[None, None]:
        """Same as `on_operation`, but async. Use sync version by default."""
        with delegate_to_subgenerator(self.on_operation()) as gen:
            for _ in gen:
                yield

    async def on_parse_async(self) -> AsyncGenerator[None, None]:
        """Same as `on_parse`, but async. Use sync version by default."""
        with delegate_to_subgenerator(self.on_parse()) as gen:
            for _ in gen:
                yield

    async def on_validation_async(self) -> AsyncGenerator[None, None]:
        """Same as `on_validation`, but async. Use sync version by default."""
        with delegate_to_subgenerator(self.on_validation()) as gen:
            for _ in gen:
                yield

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        """Same as `on_execution`, but async. Use sync version by default."""
        with delegate_to_subgenerator(self.on_execution()) as gen:
            for _ in gen:
                yield


# Builtin hooks


class AtomicMutationHook(LifecycleHook):
    """
    Hook for executing multiple GraphQL mutations atomically
    if the `@atomic` directive is used on a mutation.
    """

    priority: ClassVar[int] = HookPriority.ATOMIC_MUTATION

    @classmethod
    def is_enabled(cls) -> bool:
        return undine_settings.SCHEMA.mutation_type is not None

    def __init__(self, context: LifecycleHookContext) -> None:
        super().__init__(context)

        self.is_atomic_mutation: bool = False
        self.error: BaseException | None = None

    def on_execution(self) -> Generator[None, None, None]:
        operation_definition = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        self.is_atomic_mutation = is_atomic_mutation(operation_definition)

        if not self.is_atomic_mutation:
            yield
            return

        atomic = transaction.atomic()
        atomic.__enter__()  # noqa: PLC2801
        try:
            yield

        except BaseException as error:
            atomic.__exit__(error.__class__, error, error.__traceback__)
            raise

        else:
            if self.error is not None:
                atomic.__exit__(self.error.__class__, self.error, self.error.__traceback__)
            else:
                atomic.__exit__(None, None, None)

        finally:
            self.error = None

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        operation_definition = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        self.is_atomic_mutation = is_atomic_mutation(operation_definition)

        if not self.is_atomic_mutation:
            yield
            return

        # `transaction.atomic` is not supported in async contexts.
        raise GraphQLAsyncAtomicMutationNotSupportedError

    def resolve(self, func: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:  # type: ignore[override]
        try:
            return func(root, info, **kwargs)

        except BaseException as error:
            # If an exception is thrown in a top-level resolver, it's likely that the mutation did not complete
            # correctly (e.g. a permission or a validation error) and we should rollback the transaction.
            if self.is_atomic_mutation and len(info.path.as_list()) == 1:
                self.error = error
            raise


class RequestCacheHook(LifecycleHook):
    """Hook for caching requests based on schema `@cacheRules` directives."""

    priority: ClassVar[int] = HookPriority.RESPONSE_CACHE

    @classmethod
    def is_enabled(cls) -> bool:
        schema = undine_settings.SCHEMA
        return bool(schema.extensions.get(undine_settings.REQUEST_CACHE_ACTIVE_EXTENSIONS_KEY, False))

    @property
    def cache(self) -> BaseCache:
        return ConnectionProxy(caches, undine_settings.REQUEST_CACHE_ALIAS)  # type: ignore[return-value]

    def on_execution(self) -> Generator[None, None, None]:
        operation = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        if operation.operation != OperationType.QUERY:
            yield
            return

        fragments = get_fragment_definitions(self.context.document)  # type: ignore[arg-type]
        cache_results = RequestCacheCalculator(operation, fragments).run()

        if cache_results.cache_time <= 0:
            yield
            return

        user = self.context.request.user
        key = self.get_cache_key(user, cache_per_user=cache_results.cache_per_user)

        if undine_settings.REQUEST_CACHE_READ_PREDICATE(self.context):
            data: ResultCacheData | None = self.cache.get(key)

            if data is not None:
                self.context.result = data["result"]
                self.set_cache_read_headers(cache_results, data)
                yield
                return

        yield

        if not isinstance(self.context.result, ExecutionResult):
            return

        # Never cache errors since they can result from something transient (e.g. a connection error)
        if self.context.result.errors:
            return

        if undine_settings.REQUEST_CACHE_WRITE_PREDICATE(self.context):
            data = ResultCacheData(result=self.context.result, created_at=int(time.time()))
            self.cache.set(key, data, cache_results.cache_time)
            self.set_cache_write_headers(cache_results)

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        # We need a separate async version for caching and fetching the request user.
        # Unfortunately, there is a lot of repetition here.
        operation = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        if operation.operation != OperationType.QUERY:
            yield
            return

        fragments = get_fragment_definitions(self.context.document)  # type: ignore[arg-type]
        cache_results = RequestCacheCalculator(operation, fragments).run()

        if cache_results.cache_time <= 0:
            yield
            return

        user = await self.context.request.auser()
        key = self.get_cache_key(user, cache_per_user=cache_results.cache_per_user)

        if undine_settings.REQUEST_CACHE_READ_PREDICATE(self.context):
            data: ResultCacheData | None = await self.cache.aget(key)

            if data is not None:
                self.context.result = data["result"]
                self.set_cache_read_headers(cache_results, data)
                yield
                return

        yield

        if not isinstance(self.context.result, ExecutionResult):
            return

        # Never cache errors since they can result from something transient (e.g. a connection error)
        if self.context.result.errors:
            return

        if undine_settings.REQUEST_CACHE_WRITE_PREDICATE(self.context):
            data = ResultCacheData(result=self.context.result, created_at=int(time.time()))
            await self.cache.aset(key, data, cache_results.cache_time)
            self.set_cache_write_headers(cache_results)

    def set_cache_read_headers(self, cache_results: CacheControlResults, data: ResultCacheData) -> None:
        self.context.request.response_headers["Cache-Control"] = cache_results.to_cache_control_header()
        self.context.request.response_headers["Age"] = str(int(time.time()) - data["created_at"])

    def set_cache_write_headers(self, cache_results: CacheControlResults) -> None:
        self.context.request.response_headers["Cache-Control"] = cache_results.to_cache_control_header()
        self.context.request.response_headers["Age"] = "0"

    def get_cache_key(self, user: AbstractUser | AnonymousUser, *, cache_per_user: bool) -> str:
        key_data = CacheKeyData(
            source=self.context.source,
            variables=json.dumps(self.context.variables, separators=(",", ":"), sort_keys=True),
            operation_name=self.context.operation_name,
            extensions=json.dumps(self.context.extensions, separators=(",", ":"), sort_keys=True),
            is_authenticated=user.is_authenticated,
        )

        if cache_per_user:
            key_data["user_pk"] = user.pk

        extra_context = undine_settings.REQUEST_CACHE_EXTRA_CONTEXT(self.context)
        if extra_context:
            key_data["extra"] = json.dumps(extra_context, separators=(",", ":"), sort_keys=True)

        key = hashlib.sha256(json.dumps(key_data, separators=(",", ":")).encode()).hexdigest()
        return f"{undine_settings.REQUEST_CACHE_PREFIX}:{key}"


class VisibilityCacheHook(LifecycleHook):
    """Hook for caching the filtered introspection payload per user context."""

    priority: ClassVar[int] = HookPriority.VISIBILITY_CACHE

    @classmethod
    def is_enabled(cls) -> bool:
        if undine_settings.VISIBILITY_CACHE_TIMEOUT <= 0:
            return False

        schema = undine_settings.SCHEMA
        return bool(schema.extensions.get(undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY, False))

    @property
    def cache(self) -> BaseCache:
        return ConnectionProxy(caches, undine_settings.VISIBILITY_CACHE_ALIAS)  # type: ignore[return-value]

    def on_execution(self) -> Generator[None, None, None]:
        if not self.should_cache():
            yield
            return

        user = self.context.request.user
        key = self.get_cache_key(user)

        cached: ExecutionResult | None = self.cache.get(key)
        if cached is not None:
            self.context.result = cached
            yield
            return

        yield

        result = self.context.result
        if not isinstance(result, ExecutionResult) or result.errors:
            return

        self.cache.set(key, result, undine_settings.VISIBILITY_CACHE_TIMEOUT)

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        # We need a separate async version for caching and fetching the request user.
        # Unfortunately, there is a lot of repetition here.
        if not self.should_cache():
            yield
            return

        user = await self.context.request.auser()
        key = self.get_cache_key(user)

        cached: ExecutionResult | None = await self.cache.aget(key)
        if cached is not None:
            self.context.result = cached
            yield
            return

        yield

        result = self.context.result
        if not isinstance(result, ExecutionResult) or result.errors:
            return

        await self.cache.aset(key, result, undine_settings.VISIBILITY_CACHE_TIMEOUT)

    def should_cache(self) -> bool:
        operation = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        if operation.operation != OperationType.QUERY:
            return False

        return self.context.operation_name == "IntrospectionQuery"

    def get_cache_key(self, user: AbstractUser | AnonymousUser) -> str:
        key_data = VisibilityCacheData(user_pk=user.pk if user.is_authenticated else None)

        extra_context = undine_settings.VISIBILITY_CACHE_EXTRA_CONTEXT(self.context.request)
        if extra_context is not None:
            key_data["extra"] = extra_context

        key = hashlib.sha256(json.dumps(key_data, separators=(",", ":")).encode()).hexdigest()
        return f"{undine_settings.VISIBILITY_CACHE_PREFIX}:{key}"


class ParseCacheHook(LifecycleHook):
    """Hook for caching parsed GraphQL documents in the memory of the process."""

    priority: ClassVar[int] = HookPriority.PARSE_CACHE

    cache: ClassVar[ParseCache] = ParseCache()

    @classmethod
    def is_enabled(cls) -> bool:
        return cls.cache.max_size > 0

    def on_parse(self) -> Generator[None, None, None]:
        if self.context.result is not None or self.context.document is not None:
            yield
            return

        key = self.get_cache_key()

        document = self.cache.get(key)
        if document is not None:
            self.context.document = document
            yield
            return

        yield

        if self.context.document is not None:
            self.cache.set(key, self.context.document)

    def get_cache_key(self) -> ParseCacheKey:
        return ParseCacheKey(
            source=self.context.source,
            no_location=undine_settings.NO_ERROR_LOCATION,
            max_tokens=undine_settings.MAX_TOKENS,
        )


class ValidationCacheHook(LifecycleHook):
    """Hook for caching the validation outcome of GraphQL documents in the memory of the process."""

    priority: ClassVar[int] = HookPriority.VALIDATION_CACHE

    cache: ClassVar[ValidationCache] = ValidationCache()

    @classmethod
    def is_enabled(cls) -> bool:
        return cls.cache.max_size > 0

    def on_validation(self) -> Generator[None, None, None]:
        if self.context.result is not None or self.context.validation_errors is not None:
            yield
            return

        rules = get_validation_rules(inside_request=True)

        # Visibility is resolved against the user making the request and the values of the variables
        # they sent, so the outcome is not a function of the document and the schema alone.
        if VisibilityRule in rules:
            yield
            return

        key = self.get_cache_key(rules)

        cached_errors = self.cache.get(key)
        if cached_errors is not None:
            self.context.validation_errors = list(cached_errors)
            yield
            return

        yield

        # Errors are modified when they are added to a response, so they cannot be shared
        # between requests. Only documents that validate without errors are cached.
        validation_errors = self.context.validation_errors
        if validation_errors is not None and not validation_errors:
            self.cache.set(key, validation_errors)

    def get_cache_key(self, rules: tuple[type[ASTValidationRule], ...]) -> ValidationCacheKey:
        # Every setting that can change whether a document is valid must be part of the key.
        return ValidationCacheKey(
            schema=undine_settings.SCHEMA,
            source=self.context.source,
            rules=rules,
            max_allowed_aliases=undine_settings.MAX_ALLOWED_ALIASES,
            max_allowed_directives=undine_settings.MAX_ALLOWED_DIRECTIVES,
            max_query_complexity=undine_settings.MAX_QUERY_COMPLEXITY,
            max_list_nesting_depth=undine_settings.MAX_LIST_NESTING_DEPTH,
        )


# Decorators


# Hook defaults


def should_read_from_cache(context: LifecycleHookContext) -> bool:
    """Check if the result should be read from cache."""
    return True


def should_write_to_cache(context: LifecycleHookContext) -> bool:
    """Check if the result should be written to cache."""
    return True


def default_extra_context(context: LifecycleHookContext) -> dict[str, Any]:
    """Default extra context for the cache key."""
    return {}
