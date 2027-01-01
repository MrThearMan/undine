from __future__ import annotations

import asyncio
import dataclasses
import warnings
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator
from contextlib import AsyncExitStack, aclosing, contextmanager, nullcontext
from functools import wraps
from http import HTTPStatus
from inspect import isawaitable
from typing import TYPE_CHECKING, Any

from django.core.exceptions import ValidationError
from graphql import (
    AbortController,
    AbortedGraphQLExecutionError,
    ExecutionHooks,
    ExecutionResult,
    ExperimentalIncrementalExecutionResults,
    GraphQLError,
    MiddlewareManager,
    OperationType,
    is_non_null_type,
    parse,
)
from graphql.execution.execute import execute_subscription
from graphql.execution.executor import to_nodes
from graphql.execution.incremental.incremental_executor import IncrementalExecutor

from undine.core.reflection import cancel_awaitable
from undine.dataloaders import dataloader_operation, reset_dataloader_states
from undine.exceptions import (
    GraphQLAsyncNotSupportedError,
    GraphQLCannotUseHTTPForMutationsNonPostRequestError,
    GraphQLCannotUseMultipartMixedForMutationsError,
    GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError,
    GraphQLCannotUseMultipartMixedForQueriesError,
    GraphQLCannotUseSSEForMutationsError,
    GraphQLCannotUseSSEForMutationsNonPostRequestError,
    GraphQLCannotUseSSEForQueriesError,
    GraphQLCannotUseWebSocketsForMutationsError,
    GraphQLCannotUseWebSocketsForQueriesError,
    GraphQLErrorGroup,
    GraphQLExecutionTimeoutError,
    GraphQLIncrementalDeliveryNotRequestedError,
    GraphQLIncrementalDeliveryNotSupportedError,
    GraphQLNoExecutionResultError,
    GraphQLSubscriptionNoEventStreamError,
    GraphQLUnexpectedError,
    GraphQLUnexpectedMultiplePayloadsError,
    GraphQLUnsupportedProtocolForSubscriptionsError,
)
from undine.gql.document import get_operation_type
from undine.gql.errors import (
    get_error_execution_result,
    get_request_error_result,
    graphql_errors_hook,
    located_validation_error,
)
from undine.http.request import get_graphql_event_stream_token
from undine.lifecycle.hooks import LifecycleHook
from undine.lifecycle.managers import (
    ExecutionLifecycleHookManager,
    OperationLifecycleHookManager,
    create_lifecycle_hook_context,
    with_execution_lifecycle_hooks_manager,
    with_execution_lifecycle_hooks_manager_async,
    with_operation_lifecycle_hooks_manager,
    with_operation_lifecycle_hooks_manager_async,
    with_parse_lifecycle_hooks_manager,
    with_parse_lifecycle_hooks_manager_async,
    with_validation_lifecycle_hooks_manager,
    with_validation_lifecycle_hooks_manager_async,
)
from undine.settings import undine_settings
from undine.typing import GQLContext
from undine.validation.document import should_hide_suggestions, validate_graphql_document

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Iterable, Sequence

    from graphql import (
        AsyncWorkFinishedInfo,
        DocumentNode,
        GraphQLList,
        GraphQLObjectType,
        GraphQLOutputType,
        GraphQLResolveInfo,
    )
    from graphql.execution.collect_fields import DeferUsage, FieldDetailsList, GroupedFieldSet
    from graphql.execution.incremental.incremental_executor import DeliveryGroupMap
    from graphql.pyutils import AwaitableOrValue, Path

    from undine.http.params import GraphQLHttpParams
    from undine.lifecycle.hooks import LifecycleHookContext
    from undine.typing import DjangoRequestProtocol, GraphQLResult, GraphQLStream

__all__ = [
    "UndineExecutor",
]


# HTTP sync execution


def raised_exceptions_as_execution_results_sync[**P](
    func: Callable[P, ExecutionResult],
) -> Callable[P, ExecutionResult]:
    """Wraps raised exceptions as GraphQL ExecutionResults if they happen in `execute_graphql_sync`."""

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> ExecutionResult:
        try:
            return func(*args, **kwargs)

        except GraphQLError as error:
            return get_error_execution_result(error)

        except GraphQLErrorGroup as error:
            return get_error_execution_result(error)

        except Exception as error:  # noqa: BLE001
            return get_error_execution_result(GraphQLUnexpectedError(original_error=error))

    return wrapper


@raised_exceptions_as_execution_results_sync
def execute_graphql_http_sync(params: GraphQLHttpParams, request: DjangoRequestProtocol) -> ExecutionResult:
    """
    Executes a GraphQL operation received from an HTTP request synchronously.
    Assumes that the schema has been validated (e.g. created using `undine.schema.create.create_schema`).

    :param params: GraphQL request parameters.
    :param request: The request to use as the GraphQL execution context value.
    """
    context = create_lifecycle_hook_context(params=params, request=request)
    return _run_operation_sync(context)


@with_operation_lifecycle_hooks_manager
def _run_operation_sync(context: LifecycleHookContext) -> ExecutionResult:
    if context.result is None:
        _parse_source_sync(context)
        if context.result is None:
            _validate_document_sync(context)
            if context.result is None:
                return _execute_sync(context)

    if isawaitable(context.result):
        with _ignore_never_awaited_coroutines():
            cancel_awaitable(context.result)
            context.result = get_error_execution_result(GraphQLAsyncNotSupportedError())
        return context.result

    if isinstance(context.result, ExperimentalIncrementalExecutionResults):
        context.result = get_error_execution_result(GraphQLUnexpectedMultiplePayloadsError())
        return context.result

    return context.result  # type: ignore[return-value]


@with_parse_lifecycle_hooks_manager
def _parse_source_sync(context: LifecycleHookContext) -> None:
    if context.result is not None:
        return

    if context.document is not None:
        return

    try:
        context.document = parse(
            source=context.source,
            no_location=undine_settings.NO_ERROR_LOCATION,
            max_tokens=undine_settings.MAX_TOKENS,
            experimental_fragment_arguments=undine_settings.EXPERIMENTAL_FRAGMENT_ARGUMENTS,
        )
    except GraphQLError as error:
        context.result = get_request_error_result(error, status=HTTPStatus.BAD_REQUEST)


@with_validation_lifecycle_hooks_manager
def _validate_document_sync(context: LifecycleHookContext) -> None:
    if context.result is not None:
        return

    if context.validation_errors is None:
        context.validation_errors = validate_graphql_document(
            document=context.document,  # type: ignore[arg-type]
            variables=context.variables,
            request=context.request,
        )

    if context.validation_errors:
        context.result = get_request_error_result(context.validation_errors, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return

    try:
        operation_type = get_operation_type(context.document, context.operation_name)  # type: ignore[arg-type]
    except GraphQLError as error:
        context.result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return

    _validate_http(context, operation_type)


@with_execution_lifecycle_hooks_manager
def _execute_sync(context: LifecycleHookContext) -> ExecutionResult:
    if context.result is not None:
        return context.result  # type: ignore[return-value]

    try:
        executor = _get_executor(
            document=context.document,  # type: ignore[arg-type]
            root_value=undine_settings.ROOT_VALUE,
            request=context.request,
            variable_values=context.variables,
            operation_name=context.operation_name,
            middleware=_get_middleware_manager(context.lifecycle_hooks),
            incremental_delivery_error=GraphQLUnexpectedMultiplePayloadsError,
            # Sync execution cannot be interrupted, so it cannot time out.
            execution_timeout=None,
        )
    except GraphQLErrorGroup as error:
        context.result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return context.result

    with dataloader_operation(executor.context_value):
        result = _execute(executor)

    if executor.is_awaitable(result):
        with _ignore_never_awaited_coroutines():
            cancel_awaitable(result)  # type: ignore[arg-type]
            del result
        context.result = get_error_execution_result(GraphQLAsyncNotSupportedError())
        return context.result

    context.result = result
    return context.result  # type: ignore[return-value]


# HTTP async execution


def raised_exceptions_as_execution_results_async[**P](
    func: Callable[P, Awaitable[GraphQLResult]],
) -> Callable[P, Awaitable[GraphQLResult]]:
    """Wraps raised exceptions as GraphQL ExecutionResults if they happen in `execute_graphql_async`."""

    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> GraphQLResult:
        try:
            return await func(*args, **kwargs)

        except GraphQLError as error:
            return get_error_execution_result(error)

        except GraphQLErrorGroup as error:
            return get_error_execution_result(error)

        except Exception as error:  # noqa: BLE001
            return get_error_execution_result(GraphQLUnexpectedError(original_error=error))

    return wrapper


@raised_exceptions_as_execution_results_async
async def execute_graphql_http_async(params: GraphQLHttpParams, request: DjangoRequestProtocol) -> GraphQLResult:
    """
    Executes a GraphQL operation received from an HTTP request asynchronously.
    Assumes that the schema has been validated (e.g. created using `undine.schema.create.create_schema`).

    :param params: GraphQL request parameters.
    :param request: The request to use as the GraphQL execution context value.
    """
    context = create_lifecycle_hook_context(params=params, request=request)
    return await _run_operation_async(context)


@with_operation_lifecycle_hooks_manager_async
async def _run_operation_async(context: LifecycleHookContext) -> GraphQLResult:
    if context.result is None:
        await _parse_source_async(context)
        if context.result is None:
            await _validate_document_async(context)
            if context.result is None:
                return await _execute_async(context)

    if isinstance(context.result, AsyncIterator):
        context.result = get_error_execution_result(GraphQLUnsupportedProtocolForSubscriptionsError())
        return context.result

    if isawaitable(context.result):
        context.result = await context.result

    return context.result  # type: ignore[return-value]


@with_parse_lifecycle_hooks_manager_async
async def _parse_source_async(context: LifecycleHookContext) -> None:  # noqa: RUF029
    if context.result is not None:
        return

    if context.document is not None:
        return

    try:
        context.document = parse(
            source=context.source,
            no_location=undine_settings.NO_ERROR_LOCATION,
            max_tokens=undine_settings.MAX_TOKENS,
            experimental_fragment_arguments=undine_settings.EXPERIMENTAL_FRAGMENT_ARGUMENTS,
        )
    except GraphQLError as error:
        context.result = get_request_error_result(error, status=HTTPStatus.BAD_REQUEST)


@with_validation_lifecycle_hooks_manager_async
async def _validate_document_async(context: LifecycleHookContext) -> None:  # noqa: RUF029
    if context.result is not None:
        return

    if context.validation_errors is None:
        context.validation_errors = validate_graphql_document(
            document=context.document,  # type: ignore[arg-type]
            variables=context.variables,
            request=context.request,
        )

    if context.validation_errors:
        context.result = get_request_error_result(context.validation_errors, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return

    try:
        operation_type = get_operation_type(context.document, context.operation_name)  # type: ignore[arg-type]
    except GraphQLError as error:
        context.result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return

    if _is_websocket_request(context.request):
        _validate_websockets(context, operation_type)
    elif _is_sse_request(context.request):
        _validate_sse(context, operation_type)
    elif _is_multipart_mixed_request(context.request):
        _validate_multipart_mixed(context, operation_type)
    elif _is_incremental_request(context.request):
        _validate_incremental(context, operation_type)
    else:
        _validate_http(context, operation_type)


@with_execution_lifecycle_hooks_manager_async
async def _execute_async(context: LifecycleHookContext) -> GraphQLResult:
    if context.result is not None:
        return context.result  # type: ignore[return-value]

    execution_timeout = _ExecutionTimeout.start() if undine_settings.EXECUTION_TIMEOUT_SECONDS > 0 else None
    try:
        return await _execute_async_with_timeout(context, execution_timeout)
    finally:
        # Incremental results keep executing after this, so their timeout is stopped
        # by the executor once all of the work has finished.
        if execution_timeout is not None and not isinstance(context.result, ExperimentalIncrementalExecutionResults):
            execution_timeout.stop()


async def _execute_async_with_timeout(
    context: LifecycleHookContext,
    execution_timeout: _ExecutionTimeout | None,
) -> GraphQLResult:
    try:
        executor = _get_executor(
            document=context.document,  # type: ignore[arg-type]
            root_value=undine_settings.ROOT_VALUE,
            request=context.request,
            variable_values=context.variables,
            operation_name=context.operation_name,
            middleware=_get_middleware_manager(context.lifecycle_hooks),
            incremental_delivery_error=(
                None if _is_incremental_request(context.request) else GraphQLIncrementalDeliveryNotRequestedError
            ),
            execution_timeout=execution_timeout,
        )
    except GraphQLErrorGroup as error:
        context.result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return context.result

    with dataloader_operation(executor.context_value):
        result = _execute(executor)

        if result is None:  # pragma: no cover
            context.result = get_error_execution_result(GraphQLNoExecutionResultError())
            return context.result

        if executor.is_awaitable(result):
            result = await result  # type: ignore[misc]

    if isinstance(result, ExperimentalIncrementalExecutionResults):
        subsequent_results = _with_dataloader_operation(result.subsequent_results, executor.context_value)
        result = result._replace(subsequent_results=subsequent_results)

    context.result = result
    return context.result  # type: ignore[return-value]


# Subscription enabled execution


def raised_exceptions_as_execution_results_with_subscriptions[**P](
    func: Callable[P, Awaitable[GraphQLResult | GraphQLStream]],
) -> Callable[P, Awaitable[GraphQLResult | GraphQLStream]]:
    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> GraphQLResult | GraphQLStream:
        try:
            return await func(*args, **kwargs)

        except GraphQLError as error:
            return get_error_execution_result(error)

        except GraphQLErrorGroup as error:
            return get_error_execution_result(error)

        except Exception as error:  # noqa: BLE001
            return get_error_execution_result(GraphQLUnexpectedError(original_error=error))

    return wrapper


@raised_exceptions_as_execution_results_with_subscriptions
async def execute_graphql_with_subscription(
    params: GraphQLHttpParams,
    request: DjangoRequestProtocol,
) -> GraphQLResult | GraphQLStream:
    """
    Executes a GraphQL operation with subscriptions support asynchronously.
    Assumes that the schema has been validated (e.g. created using `undine.schema.create.create_schema`).

    :param params: GraphQL request parameters.
    :param request: The request to use as the GraphQL execution context value.
    """
    context = create_lifecycle_hook_context(params=params, request=request)
    return await _run_operation_with_subscription(context)


async def _run_operation_with_subscription(context: LifecycleHookContext) -> GraphQLResult | GraphQLStream:
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(OperationLifecycleHookManager(hooks=context.lifecycle_hooks))

        result = await _run_operation_steps(context)
        if not isinstance(result, AsyncGenerator):
            return result

        # A subscription operation is not over until its event stream ends,
        # so its operation hooks must stay open after this function returns.
        return _with_operation_hooks(result, stack.pop_all())


async def _run_operation_steps(context: LifecycleHookContext) -> GraphQLResult | GraphQLStream:
    if context.result is None:
        await _parse_source_async(context)
        if context.result is None:
            await _validate_document_async(context)
            if context.result is None:
                operation_type = get_operation_type(context.document, context.operation_name)  # type: ignore[arg-type]
                if operation_type == OperationType.SUBSCRIPTION:
                    return await _subscribe(context)
                return await _execute_async(context)

    if isawaitable(context.result):
        context.result = await context.result

    return context.result


async def _with_operation_hooks(stream: AsyncGenerator[ExecutionResult], hooks: AsyncExitStack) -> GraphQLStream:
    """Close the operation lifecycle hooks once the subscription event stream ends."""
    async with hooks, aclosing(stream):
        async for result in stream:
            yield result


async def _subscribe(context: LifecycleHookContext) -> ExecutionResult | GraphQLStream:
    """Executes a subscription operation. See: `graphql.execution.subscribe.subscribe`."""
    try:
        executor = _get_executor(
            document=context.document,  # type: ignore[arg-type]
            root_value=undine_settings.ROOT_VALUE,
            request=context.request,
            variable_values=context.variables,
            operation_name=context.operation_name,
            middleware=_get_middleware_manager(context.lifecycle_hooks),
            # Subscriptions reject incremental delivery by themselves.
            incremental_delivery_error=None,
            execution_timeout=None,
        )
    except GraphQLErrorGroup as error:
        return get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)

    result_or_stream = await _create_source_event_stream(executor)
    if isinstance(result_or_stream, ExecutionResult):
        return result_or_stream

    return _map_source_to_response(source=result_or_stream, executor=executor, context=context)


async def _create_source_event_stream(executor: UndineExecutor) -> AsyncIterable[Any] | ExecutionResult:
    """
    A source event stream represents a sequence of events,
    each of which triggers a GraphQL execution for that event.
    """
    try:
        with dataloader_operation(executor.context_value):
            event_stream = execute_subscription(executor)
            if executor.is_awaitable(event_stream):
                event_stream = await event_stream

    except GraphQLError as error:
        return get_error_execution_result(error)

    except GraphQLErrorGroup as error:
        return get_error_execution_result(error)

    if not isinstance(event_stream, AsyncIterable):
        return get_error_execution_result(GraphQLSubscriptionNoEventStreamError())

    return event_stream


async def _map_source_to_response(
    source: AsyncIterable[Any],
    executor: UndineExecutor,
    context: LifecycleHookContext,
) -> GraphQLStream:
    """
    For each payload yielded from a subscription,
    map it over the normal GraphQL `execute` function, with `payload` as the `root_value`.
    """
    manager = aclosing(source) if isinstance(source, AsyncGenerator) else nullcontext()

    async with manager:
        stream = aiter(source)

        while True:
            context.result = None

            # The result is yielded outside of the hooks, since delivering it to the client is not
            # part of the execution step. Staying inside the hooks would also suspend them until the
            # client asks for the next result, which can happen in a different asyncio task.
            async with ExecutionLifecycleHookManager(hooks=context.lifecycle_hooks):
                if context.result is None:
                    try:
                        payload = await _next_payload(stream=stream, executor=executor)
                    except StopAsyncIteration:
                        break

                    context.result = await _execute_event(payload=payload, executor=executor)

            yield context.result  # type: ignore[misc]


async def _next_payload(stream: AsyncIterator[Any], executor: UndineExecutor) -> Any:
    # All events share the operation's context, so DataLoader states are reset
    # for each event. Producing and executing an event use the same state.
    reset_dataloader_states(executor.context_value)

    with dataloader_operation(executor.context_value):
        return await anext(stream)


async def _execute_event(payload: Any, executor: UndineExecutor) -> ExecutionResult:
    """Execute the GraphQL operation for a single event from a subscription's event stream."""
    if isinstance(payload, GraphQLError):
        return get_error_execution_result(payload)

    if isinstance(payload, GraphQLErrorGroup):
        return get_error_execution_result(payload)

    event_executor: UndineExecutor = executor.build_per_event_executor(payload)  # type: ignore[assignment]

    with dataloader_operation(event_executor.context_value):
        # Result cannot be incremental for a subscription
        result: AwaitableOrValue[ExecutionResult] = _execute(event_executor)  # type: ignore[assignment]
        return await result if event_executor.is_awaitable(result) else result  # type: ignore[misc,return-value]


# Helpers


async def _with_dataloader_operation[T](results: AsyncGenerator[T], context: GQLContext) -> AsyncGenerator[T]:
    """
    Subsequent results of an incremental operation are executed while they are consumed,
    which happens outside the operation's execution. Use the operation's DataLoader state for that work too.
    """
    async with aclosing(results):
        while True:
            with dataloader_operation(context):
                try:
                    result = await anext(results)
                except StopAsyncIteration:
                    return

            yield result


def _validate_http(context: LifecycleHookContext, operation_type: OperationType) -> None:
    error: GraphQLError

    if operation_type == OperationType.MUTATION and context.request.method != "POST":
        error = GraphQLCannotUseHTTPForMutationsNonPostRequestError()
        context.result = get_request_error_result(error, headers={"Allow": "POST"})
        return

    if operation_type == OperationType.SUBSCRIPTION:
        # Not '405' like the error's own status, since the problem is not the HTTP method.
        error = GraphQLUnsupportedProtocolForSubscriptionsError()
        context.result = get_request_error_result(error, status=HTTPStatus.UNPROCESSABLE_ENTITY)
        return


def _validate_multipart_mixed(context: LifecycleHookContext, operation_type: OperationType) -> None:
    error: GraphQLError

    if operation_type == OperationType.QUERY and not undine_settings.ALLOW_QUERIES_WITH_MULTIPART_MIXED:
        error = GraphQLCannotUseMultipartMixedForQueriesError()
        context.result = get_request_error_result(error)
        return

    if operation_type == OperationType.MUTATION:
        if not undine_settings.ALLOW_MUTATIONS_WITH_MULTIPART_MIXED:
            error = GraphQLCannotUseMultipartMixedForMutationsError()
            context.result = get_request_error_result(error)
            return

        if context.request.method != "POST":
            error = GraphQLCannotUseMultipartMixedForMutationsNonPostRequestError()
            context.result = get_request_error_result(error)
            return


def _validate_incremental(context: LifecycleHookContext, operation_type: OperationType) -> None:
    error: GraphQLError

    if not undine_settings.EXPERIMENTAL_INCREMENTAL_DELIVERY:
        error = GraphQLIncrementalDeliveryNotSupportedError()
        context.result = get_request_error_result(error)
        return

    if operation_type == OperationType.MUTATION and context.request.method != "POST":
        error = GraphQLCannotUseHTTPForMutationsNonPostRequestError()
        context.result = get_request_error_result(error)
        return

    if operation_type == OperationType.SUBSCRIPTION:
        error = GraphQLUnsupportedProtocolForSubscriptionsError()
        context.result = get_request_error_result(error)
        return


def _validate_sse(context: LifecycleHookContext, operation_type: OperationType) -> None:
    error: GraphQLError

    if operation_type == OperationType.QUERY and not undine_settings.ALLOW_QUERIES_WITH_SSE:
        error = GraphQLCannotUseSSEForQueriesError()
        context.result = get_request_error_result(error)
        return

    if operation_type == OperationType.MUTATION:
        if not undine_settings.ALLOW_MUTATIONS_WITH_SSE:
            error = GraphQLCannotUseSSEForMutationsError()
            context.result = get_request_error_result(error)
            return

        if context.request.method != "POST":
            error = GraphQLCannotUseSSEForMutationsNonPostRequestError()
            context.result = get_request_error_result(error)
            return


def _validate_websockets(context: LifecycleHookContext, operation_type: OperationType) -> None:
    error: GraphQLError

    if operation_type == OperationType.QUERY and not undine_settings.ALLOW_QUERIES_WITH_WEBSOCKETS:
        error = GraphQLCannotUseWebSocketsForQueriesError()
        context.result = get_request_error_result(error)
        return

    if operation_type == OperationType.MUTATION and not undine_settings.ALLOW_MUTATIONS_WITH_WEBSOCKETS:
        error = GraphQLCannotUseWebSocketsForMutationsError()
        context.result = get_request_error_result(error)
        return


def _is_multipart_mixed_request(request: DjangoRequestProtocol) -> bool:
    """Check if the given request is a multipart/mixed request."""
    if not hasattr(request, "response_content_type"):
        return False

    return request.response_content_type.match("multipart/mixed; boundary=graphql; subscriptionSpec=1.0")


def _is_incremental_request(request: DjangoRequestProtocol) -> bool:
    """Check if the given request is an incremental request."""
    if not hasattr(request, "response_content_type"):
        return False

    return request.response_content_type.match("multipart/mixed; boundary=graphql")


def _is_sse_request(request: DjangoRequestProtocol) -> bool:
    """Check if the given request is a Server-Sent Events request."""
    if get_graphql_event_stream_token(request):
        return True

    if not hasattr(request, "response_content_type"):
        return False

    return request.response_content_type.match("text/event-stream")


def _is_websocket_request(request: DjangoRequestProtocol) -> bool:
    """Check if the given request is a WebSocket request."""
    return request.method == "WEBSOCKET"


def _get_executor(
    *,
    document: DocumentNode,
    root_value: Any,
    request: DjangoRequestProtocol,
    variable_values: dict[str, Any],
    operation_name: str | None,
    middleware: MiddlewareManager | None,
    incremental_delivery_error: type[GraphQLError] | None,
    execution_timeout: _ExecutionTimeout | None,
) -> UndineExecutor:
    executor_or_errors = undine_settings.EXECUTOR_CLASS.build(
        schema=undine_settings.SCHEMA,
        document=document,
        root_value=root_value,
        context_value=GQLContext(request=request),
        raw_variable_values=variable_values,
        operation_name=operation_name,
        middleware=middleware,
        hide_suggestions=should_hide_suggestions(),
        enable_early_execution=undine_settings.INCREMENTAL_DELIVERY_EARLY_EXECUTION,
        abort_signal=None if execution_timeout is None else execution_timeout.controller.signal,
        hooks=None if execution_timeout is None else ExecutionHooks(async_work_finished=execution_timeout.on_finished),
    )

    if isinstance(executor_or_errors, list):
        raise GraphQLErrorGroup(errors=executor_or_errors)

    executor_or_errors.incremental_delivery_error = incremental_delivery_error  # type: ignore[attr-defined]
    return executor_or_errors  # type: ignore[return-value]


@dataclasses.dataclass(slots=True, kw_only=True)
class _ExecutionTimeout:
    controller: AbortController
    timer: asyncio.TimerHandle

    @classmethod
    def start(cls) -> _ExecutionTimeout:
        controller = AbortController()
        loop = asyncio.get_running_loop()
        timer = loop.call_later(
            undine_settings.EXECUTION_TIMEOUT_SECONDS,
            controller.abort,
            GraphQLExecutionTimeoutError(),
        )
        return cls(controller=controller, timer=timer)

    def stop(self) -> None:
        self.timer.cancel()

    def on_finished(self, info: AsyncWorkFinishedInfo) -> None:
        self.stop()


def _get_middleware_manager(lifecycle_hooks: list[LifecycleHook]) -> MiddlewareManager | None:
    hooks = [hook for hook in lifecycle_hooks if hook.__class__.resolve != LifecycleHook.resolve]
    return MiddlewareManager(*reversed(hooks)) if hooks else None


@contextmanager
def _ignore_never_awaited_coroutines() -> Generator[None, None, None]:
    """
    Ignore warnings about coroutines that are never awaited.

    A cancelled sync mode result wraps coroutines that graphql-core created for async resolvers.
    Cancelling the result cannot close them, since they were never started. They are discarded
    on purpose, so the warning is expected. The warning is emitted when the last reference
    to the cancelled result is dropped, so that must happen inside this context.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="coroutine .* was never awaited", category=RuntimeWarning)
        yield


def _execute(executor: UndineExecutor) -> AwaitableOrValue[GraphQLResult]:
    try:
        data = executor.execute_operation()

    except GraphQLErrorGroup as err:
        return get_error_execution_result([*executor.collected_errors.errors, *err.flatten()])

    if executor.is_awaitable(data):

        async def await_result() -> GraphQLResult:
            try:
                awaited_data = await data  # type: ignore[misc]

            except GraphQLErrorGroup as err:
                return get_error_execution_result([*executor.collected_errors.errors, *err.flatten()])

            except AbortedGraphQLExecutionError as error:
                return get_error_execution_result(error.reason)

            if isinstance(awaited_data, ExecutionResult) and awaited_data.errors is not None:
                graphql_errors_hook(awaited_data.errors)

            if (
                isinstance(awaited_data, ExperimentalIncrementalExecutionResults)
                and awaited_data.initial_result.errors is not None
            ):
                graphql_errors_hook(awaited_data.initial_result.errors)

            return awaited_data

        return await_result()

    if isinstance(data, ExecutionResult) and data.errors is not None:
        graphql_errors_hook(data.errors)

    if isinstance(data, ExperimentalIncrementalExecutionResults) and data.initial_result.errors is not None:
        graphql_errors_hook(data.initial_result.errors)

    return data


# Contexts


class UndineExecutor(IncrementalExecutor):
    """Custom GraphQL executor class."""

    incremental_delivery_error: type[GraphQLError] | None = None
    """
    Error to raise if the operation would produce multiple payloads due to `@defer` or `@stream`.
    If `None`, incremental delivery is allowed.
    """

    def execute_collected_root_fields(
        self,
        root_type: GraphQLObjectType,
        root_value: Any,
        grouped_field_set: GroupedFieldSet,
        serially: bool,  # noqa: FBT001
        new_defer_usages: Sequence[DeferUsage],
    ) -> AwaitableOrValue[dict[str, Any]]:
        if new_defer_usages:
            self.check_incremental_delivery_allowed()

        return super().execute_collected_root_fields(
            root_type,
            root_value,
            grouped_field_set,
            serially,
            new_defer_usages,
        )

    def execute_collected_subfields(  # noqa: PLR0917
        self,
        parent_type: GraphQLObjectType,
        source_value: Any,
        path: Path,
        grouped_field_set: GroupedFieldSet,
        new_defer_usages: Sequence[DeferUsage],
        field_details_list: FieldDetailsList,
        delivery_group_map: DeliveryGroupMap | None,
    ) -> AwaitableOrValue[dict[str, Any]]:
        if new_defer_usages:
            self.check_incremental_delivery_allowed()

        return super().execute_collected_subfields(
            parent_type,
            source_value,
            path,
            grouped_field_set,
            new_defer_usages,
            field_details_list,
            delivery_group_map,
        )

    def complete_list_value(  # noqa: PLR0917
        self,
        return_type: GraphQLList[GraphQLOutputType],
        field_details_list: FieldDetailsList,
        info: GraphQLResolveInfo,
        path: Path,
        result: AsyncIterable[Any] | Iterable[Any],
        position_context: DeliveryGroupMap | None,
    ) -> AwaitableOrValue[list[Any]]:
        stream_usage = self.get_stream_usage(field_details_list, path)
        if stream_usage is not None:
            self.check_incremental_delivery_allowed()

        return super().complete_list_value(
            return_type,
            field_details_list,
            info,
            path,
            result,
            position_context,
        )

    def check_incremental_delivery_allowed(self) -> None:
        if self.incremental_delivery_error is not None:
            raise self.incremental_delivery_error

    def handle_field_error(
        self,
        raw_error: Exception,
        return_type: GraphQLOutputType,
        field_details_list: FieldDetailsList,
        path: Path,
    ) -> None:
        match raw_error:
            case ValidationError():
                error_group = located_validation_error(
                    raw_error,
                    to_nodes(field_details_list),
                    path.as_list(),
                )
                self.handle_field_errors_group(
                    error_group,
                    return_type,
                    field_details_list,
                    path,
                )

            case GraphQLErrorGroup():
                self.handle_field_errors_group(
                    raw_error,
                    return_type,
                    field_details_list,
                    path,
                )

            case _:
                super().handle_field_error(
                    raw_error=raw_error,
                    return_type=return_type,
                    field_details_list=field_details_list,
                    path=path,
                )

    def handle_field_errors_group(
        self,
        raw_error: GraphQLErrorGroup,
        return_type: GraphQLOutputType,
        field_details_list: FieldDetailsList,
        path: Path,
    ) -> None:
        for err in raw_error.flatten():
            if not err.path:
                err.path = path.as_list()
            if not err.nodes:
                err.nodes = to_nodes(field_details_list)  # type: ignore[assignment]

        if self.error_propagation and is_non_null_type(return_type):
            raise raw_error

        # graphql-core keeps only one error per nulled position, since it expects one error per field.
        # All errors in the group belong to this field, so the rest are added after the first one.
        first_error, *other_errors = raw_error.flatten()
        self.collected_errors.add(first_error, path)
        self.collected_errors.errors.extend(other_errors)
