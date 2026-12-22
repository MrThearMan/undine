from __future__ import annotations

import asyncio
import dataclasses
import functools
import hashlib
import io
import json
from abc import ABC, abstractmethod
from contextlib import suppress
from functools import cached_property
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, ClassVar

from asgiref.sync import async_to_sync
from asgiref.typing import HTTPResponseBodyEvent, HTTPResponseStartEvent
from channels import DEFAULT_CHANNEL_LAYER
from channels.auth import AuthMiddlewareStack
from channels.consumer import AsyncConsumer
from channels.db import aclose_old_connections
from channels.exceptions import StopConsumer
from channels.layers import get_channel_layer
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from channels.utils import await_many_dispatch
from django.core.handlers.asgi import ASGIRequest
from django.http import HttpResponse
from django.urls import re_path
from graphql import GraphQLError

from undine.exceptions import (
    ChannelLayerMissingError,
    ContinueConsumer,
    GraphQLErrorGroup,
    GraphQLSSEOperationIdMissingError,
    GraphQLSSESingleConnectionNotAuthenticatedError,
    GraphQLSSEStreamNotOpenError,
    GraphQLSSEStreamTokenMissingError,
    GraphQLUnexpectedError,
)
from undine.gql.errors import get_error_execution_result
from undine.http.params import GraphQLRequestParamsParser
from undine.http.request import get_graphql_event_stream_token
from undine.http.responses import HttpMethodNotAllowedResponse, HttpUnsupportedContentTypeResponse
from undine.settings import undine_settings
from undine.subscriptions.brokers import SubscriptionBroker, SubscriptionEventBuffer
from undine.transport.sse.single_connection import GraphQLOverSSESCHandler, SSEClaimStore, SSERequest, SSESessionStore
from undine.transport.websocket import GraphQLOverWebSocketHandler
from undine.typing import (
    SignalSubscriptionEvent,
    SSEOperationCancelEvent,
    SSEOperationResultEvent,
    SSEStreamCloseEvent,
    SSEStreamOpenEvent,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable

    from asgiref.typing import (
        ASGI3Application,
        ASGIReceiveCallable,
        ASGISendCallable,
        HTTPDisconnectEvent,
        HTTPRequestEvent,
        WebSocketConnectEvent,
        WebSocketDisconnectEvent,
        WebSocketReceiveEvent,
    )
    from channels.layers import BaseChannelLayer
    from django.core.handlers.asgi import ASGIHandler

    from undine.http.params import GraphQLHttpParams
    from undine.typing import DjangoRequestProtocol, HTTPASGIScope

__all__ = [
    "ChannelLayerSubscriptionBroker",
    "get_channel_layer_or_raise",
    "get_sse_enabled_app",
    "get_websocket_and_sse_enabled_app",
    "get_websocket_enabled_app",
]


# App wrappers


def get_websocket_enabled_app(django_application: ASGIHandler) -> Any:  # pragma: no cover
    """
    Create the default routing configuration for supporting GraphQL over WebSocket.

    >>> # asgi.py
    >>> import os
    >>>
    >>> from django.core.asgi import get_asgi_application
    >>>
    >>> os.environ.setdefault("DJANGO_SETTINGS_MODULE", "...")
    >>> django_application = get_asgi_application()
    >>>
    >>> # Needs to be imported after 'django_application' is created!
    >>> from undine.integrations.channels import get_websocket_enabled_app
    >>>
    >>> application = get_websocket_enabled_app(django_application)
    """
    websocket_urlpatterns = [re_path(undine_settings.WEBSOCKET_PATH, GraphQLWebSocketConsumer.as_asgi())]  # type: ignore[arg-type]

    return ProtocolTypeRouter({
        "http": django_application,
        "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(websocket_urlpatterns))),  # type: ignore[arg-type]
    })


def get_sse_enabled_app(django_application: ASGIHandler) -> Any:  # pragma: no cover
    """
    Create the default routing configuration for supporting GraphQL over Server-Sent Events.
    Only required when using the single connection mode.

    >>> # asgi.py
    >>> import os
    >>>
    >>> from django.core.asgi import get_asgi_application
    >>>
    >>> os.environ.setdefault("DJANGO_SETTINGS_MODULE", "...")
    >>> django_application = get_asgi_application()
    >>>
    >>> # Needs to be imported after 'django_application' is created!
    >>> from undine.integrations.channels import get_sse_enabled_app
    >>>
    >>> application = get_sse_enabled_app(django_application)
    """
    return GraphQLSSERouter(django_application=django_application)  # type: ignore[arg-type]


def get_websocket_and_sse_enabled_app(django_application: ASGIHandler) -> Any:  # pragma: no cover
    """
    Create the default routing configuration for supporting GraphQL over WebSocket and SSE.

    >>> # asgi.py
    >>> import os
    >>>
    >>> from django.core.asgi import get_asgi_application
    >>>
    >>> os.environ.setdefault("DJANGO_SETTINGS_MODULE", "...")
    >>> django_application = get_asgi_application()
    >>>
    >>> # Needs to be imported after 'django_application' is created!
    >>> from undine.integrations.channels import get_websocket_and_sse_enabled_app
    >>>
    >>> application = get_websocket_and_sse_enabled_app(django_application)
    """
    websocket_urlpatterns = [re_path(undine_settings.WEBSOCKET_PATH, GraphQLWebSocketConsumer.as_asgi())]  # type: ignore[arg-type]

    return ProtocolTypeRouter({
        "http": get_sse_enabled_app(django_application),
        "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(websocket_urlpatterns))),  # type: ignore[arg-type]
    })


# Channel layer


def get_channel_layer_or_raise(alias: str) -> BaseChannelLayer:
    """
    Get the channel layer configured for the given alias.

    :raises ChannelLayerMissingError: No channel layer has been configured for the alias.
    """
    channel_layer: BaseChannelLayer | None = get_channel_layer(alias)
    if channel_layer is None:
        raise ChannelLayerMissingError(alias=alias)
    return channel_layer


# Signal subscriptions


class ChannelLayerSubscriptionBroker(SubscriptionBroker):
    """
    Broker that moves signal subscription events between processes using a channel layer.

    Cross-process delivery needs a channel layer that every process shares, such as
    `channels_redis`. The in-memory channel layer is local to one process, so with it
    this broker delivers no more widely than the in-memory broker does.

    A channel layer drops events for a channel whose queue is full, and it drops them without
    telling the publisher. Keep the channel layer's `capacity` at or above the `max_backlog`
    of each subscription, so that a subscriber that falls behind ends with a
    `GraphQLSubscriptionBacklogFullError` instead of a gap it cannot detect.
    """

    channel_layer_alias: ClassVar[str] = DEFAULT_CHANNEL_LAYER

    @property
    def channel_layer(self) -> BaseChannelLayer:
        return get_channel_layer_or_raise(self.channel_layer_alias)

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        message = SignalSubscriptionEvent(type="undine.signal.event", payload=payload)
        async_to_sync(self.channel_layer.group_send)(group=topic, message=message)  # type: ignore[arg-type]

    async def subscribe(self, topic: str, *, max_backlog: int) -> AsyncGenerator[dict[str, Any], None]:
        channel_layer = self.channel_layer
        channel_name = await channel_layer.new_channel()
        await channel_layer.group_add(group=topic, channel=channel_name)

        buffer = SubscriptionEventBuffer(max_backlog=max_backlog)
        receiving = asyncio.create_task(
            self.receive_into(buffer, channel_layer=channel_layer, channel_name=channel_name),
        )

        try:
            async for payload in buffer.stream():
                yield payload
        finally:
            receiving.cancel()
            with suppress(asyncio.CancelledError):
                await receiving
            await channel_layer.group_discard(group=topic, channel=channel_name)

    async def receive_into(
        self,
        buffer: SubscriptionEventBuffer,
        *,
        channel_layer: BaseChannelLayer,
        channel_name: str,
    ) -> None:
        """
        Move events from the channel to the buffer as they arrive.

        Draining the channel eagerly keeps the buffer the bound that fills up first,
        so that a subscriber that falls behind is told about it.
        """
        while True:
            message = await channel_layer.receive(channel_name)
            buffer.put(message["payload"])


# Websockets


class GraphQLWebSocketConsumer(AsyncConsumer):
    """Channels consumer receiving messages from the WebSocket for the GraphQL over WebSocket Protocol."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.handler = GraphQLOverWebSocketHandler(websocket=self)  # type: ignore[arg-type]

    async def websocket_connect(self, message: WebSocketConnectEvent) -> None:
        await self.handler.connect()

    async def websocket_receive(self, message: WebSocketReceiveEvent) -> None:
        await self.handler.receive(data=message["text"])

    async def websocket_disconnect(self, message: WebSocketDisconnectEvent) -> None:
        await self.handler.disconnect()
        await aclose_old_connections()
        raise StopConsumer


# SSE (signaler)


@dataclasses.dataclass(slots=True, kw_only=True)
class ChannelLayerSSESignaler:
    """Implements `SSESignaler` using Django Channels' channel layer."""

    channel_layer: BaseChannelLayer
    channel_name: str

    def get_stream_group_name(self, stream_token: str) -> str:
        return f"graphql.sse.stream.{stream_token}"

    def get_stream_open_group_name(self, stream_token: str) -> str:
        return f"graphql.sse.stream.open.{stream_token}"

    def get_all_operations_group_name(self, stream_token: str) -> str:
        return f"graphql.sse.ops.{stream_token}"

    def get_operation_group_name(self, stream_token: str, operation_id: str) -> str:
        op_hash = hashlib.md5(operation_id.encode(), usedforsecurity=False).hexdigest()
        return f"graphql.sse.op.{stream_token}.{op_hash}"

    # Sending

    async def signal_stream_open(self, stream_token: str) -> None:
        group = self.get_stream_open_group_name(stream_token)
        message = SSEStreamOpenEvent(type="sse.stream.open")
        await self.channel_layer.group_send(group=group, message=message)  # type: ignore[arg-type]

    async def signal_stream_close(self, stream_token: str) -> None:
        group = self.get_stream_group_name(stream_token)
        message = SSEStreamCloseEvent(type="sse.stream.close")
        await self.channel_layer.group_send(group=group, message=message)  # type: ignore[arg-type]

    async def signal_operation_event(self, stream_token: str, event: str) -> None:
        group = self.get_stream_group_name(stream_token)
        message = SSEOperationResultEvent(type="sse.operation.event", event=event)
        await self.channel_layer.group_send(group=group, message=message)  # type: ignore[arg-type]

    async def signal_operation_cancel(self, stream_token: str, operation_id: str) -> None:
        group = self.get_operation_group_name(stream_token, operation_id)
        message = SSEOperationCancelEvent(type="sse.operation.cancel")
        await self.channel_layer.group_send(group=group, message=message)  # type: ignore[arg-type]

    async def signal_operation_cancel_all(self, stream_token: str) -> None:
        group = self.get_all_operations_group_name(stream_token)
        message = SSEOperationCancelEvent(type="sse.operation.cancel")
        await self.channel_layer.group_send(group=group, message=message)  # type: ignore[arg-type]

    # Join groups

    async def register_stream(self, stream_token: str) -> None:
        group = self.get_stream_group_name(stream_token)
        await self.channel_layer.group_add(group=group, channel=self.channel_name)

    async def register_stream_open(self, stream_token: str) -> None:
        group = self.get_stream_open_group_name(stream_token)
        await self.channel_layer.group_add(group=group, channel=self.channel_name)

    async def register_operation(self, stream_token: str, operation_id: str) -> None:
        operation_group = self.get_operation_group_name(stream_token, operation_id)
        all_operations_group = self.get_all_operations_group_name(stream_token)
        await self.channel_layer.group_add(group=operation_group, channel=self.channel_name)
        await self.channel_layer.group_add(group=all_operations_group, channel=self.channel_name)

    # Leave groups

    async def unregister_stream(self, stream_token: str) -> None:
        group = self.get_stream_group_name(stream_token)
        await self.channel_layer.group_discard(group=group, channel=self.channel_name)

    async def unregister_stream_open(self, stream_token: str) -> None:
        group = self.get_stream_open_group_name(stream_token)
        await self.channel_layer.group_discard(group=group, channel=self.channel_name)

    async def unregister_operation(self, stream_token: str, operation_id: str) -> None:
        operation_group = self.get_operation_group_name(stream_token, operation_id)
        all_operations_group = self.get_all_operations_group_name(stream_token)
        await self.channel_layer.group_discard(group=operation_group, channel=self.channel_name)
        await self.channel_layer.group_discard(group=all_operations_group, channel=self.channel_name)


# SSE (consumers)


class GraphQLSSESingleConnectionConsumer(ABC, AsyncConsumer):
    """Base consumer for GraphQL over Server-Sent Events in Single Connection mode."""

    scope: HTTPASGIScope  # type: ignore[assignment]
    base_send: ASGISendCallable
    channel_layer: BaseChannelLayer
    channel_layer_alias: ClassVar[str]
    channel_name: str
    channel_receive: ASGIReceiveCallable
    handler: GraphQLOverSSESCHandler

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.messages: list[HTTPRequestEvent] = []

    async def __call__(self, scope: HTTPASGIScope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:  # type: ignore[override]
        channel_layer = get_channel_layer_or_raise(self.channel_layer_alias)

        self.scope = scope
        self.base_send = send
        self.channel_layer = channel_layer
        self.channel_name: str = await self.channel_layer.new_channel()
        self.channel_receive: ASGIReceiveCallable = functools.partial(self.channel_layer.receive, self.channel_name)  # type: ignore[assignment]

        self.handler = GraphQLOverSSESCHandler(
            signaler=ChannelLayerSSESignaler(channel_layer=self.channel_layer, channel_name=self.channel_name),
            session=SSESessionStore(session=scope["session"]),
            claims=SSEClaimStore(),
        )

        with suppress(StopConsumer):
            await self.dispatch_loop(receive)

    async def dispatch_loop(self, receive: ASGIReceiveCallable) -> None:
        await await_many_dispatch([receive, self.channel_receive], self.dispatch)  # type: ignore[list-item]

    @cached_property
    def request(self) -> DjangoRequestProtocol:
        return SSERequest(scope=self.scope, messages=self.messages)  # type: ignore[return-value]

    # HTTP interface

    async def http_request(self, message: HTTPRequestEvent) -> None:
        self.messages.append(message)
        if message.get("more_body"):
            return

        if not self.request.user.is_authenticated:
            await self.send_graphql_error_response(error=GraphQLSSESingleConnectionNotAuthenticatedError())
            await aclose_old_connections()
            raise StopConsumer

        try:
            await self.handle()

        except ContinueConsumer:
            return

        except (GraphQLError, GraphQLErrorGroup) as error:
            await self.send_graphql_error_response(error=error)

        except Exception as error:  # noqa: BLE001
            await self.send_graphql_error_response(error=GraphQLUnexpectedError(original_error=error))

        with suppress(Exception):
            await self.disconnect()
        await aclose_old_connections()
        raise StopConsumer

    async def http_disconnect(self, message: HTTPDisconnectEvent) -> None:
        with suppress(Exception):
            await self.disconnect()
        await aclose_old_connections()
        raise StopConsumer

    # Consumer interface

    @abstractmethod
    async def handle(self) -> None:
        """Handle the incoming request. Raised exceptions are sent to the client."""

    async def disconnect(self) -> None:
        """Additional logic to run before the consumer is disconnected. Raised exceptions are suppressed."""

    # Sending helpers

    async def send_http_response(self, *, response: HttpResponse) -> None:
        await self.send_headers(status=HTTPStatus(response.status_code), headers=dict(response.headers))
        await self.send_body(body=response.content.decode("utf-8"))

    async def send_graphql_error_response(self, *, error: GraphQLError | GraphQLErrorGroup) -> None:
        result = get_error_execution_result(error)
        status = HTTPStatus.INTERNAL_SERVER_ERROR
        if isinstance(error, GraphQLError) and error.extensions:
            status = error.extensions.get("status_code", status)

        body = json.dumps(result.formatted, separators=(",", ":"))
        headers = {
            "Content-Type": "application/json; charset=utf-8",
        }

        await self.send_headers(status=status, headers=headers)
        await self.send_body(body=body)

    async def send_headers(self, *, status: HTTPStatus, headers: dict[str, Any] | None = None) -> None:
        headers = {key.title(): value for key, value in (headers or {}).items()}
        headers_array = [(bytes(key, "ascii"), bytes(value, "latin1")) for key, value in headers.items()]

        await self.send(
            HTTPResponseStartEvent(  # type: ignore[arg-type]
                type="http.response.start",
                status=status,
                headers=headers_array,
                trailers=False,
            ),
        )

    async def send_body(self, *, body: str, more_body: bool = False) -> None:
        await self.send(
            HTTPResponseBodyEvent(  # type: ignore[arg-type]
                type="http.response.body",
                body=body.encode("utf-8"),
                more_body=more_body,
            ),
        )


class SSEStreamReservationConsumer(GraphQLSSESingleConnectionConsumer):
    """
    A consumer handling event stream reservation for
    GraphQL over Server-Sent Events in Single Connection mode.
    """

    async def handle(self) -> None:
        stream_token = await self.handler.reserve_stream()

        response = HttpResponse(
            content=stream_token,
            content_type="text/plain; charset=utf-8",
            status=HTTPStatus.CREATED,
        )
        await self.send_http_response(response=response)


class SSEEventStreamConsumer(GraphQLSSESingleConnectionConsumer):
    """
    A consumer handling the opened event stream for
    GraphQL over Server-Sent Events in Single Connection mode.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._stream_opened: bool = False
        self._keep_alive_task: asyncio.Task[None] | None = None

    async def dispatch_loop(self, receive: ASGIReceiveCallable) -> None:
        self._keep_alive_task = asyncio.create_task(self._keep_alive())
        try:
            await await_many_dispatch([receive, self.channel_receive], self.dispatch)  # type: ignore[list-item]
        finally:
            self._keep_alive_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._keep_alive_task

    async def _keep_alive(self) -> None:
        interval = undine_settings.SSE_KEEP_ALIVE_INTERVAL
        if not interval:
            return
        while True:
            await asyncio.sleep(interval)
            await self.send_body(body=":\n\n", more_body=True)

    # Implementation

    async def handle(self) -> None:
        stream_token = get_graphql_event_stream_token(self.request)
        if not stream_token:
            raise GraphQLSSEStreamTokenMissingError

        await self.handler.open_event_stream(stream_token)

        headers: dict[str, str] = {
            "Connection": "keep-alive",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Content-Type": "text/event-stream; charset=utf-8",
        }

        await self.send_headers(status=HTTPStatus.OK, headers=headers)
        await self.send_body(body=":\n\n", more_body=True)
        self._stream_opened = True

        raise ContinueConsumer

    async def disconnect(self) -> None:
        stream_token = get_graphql_event_stream_token(self.request)
        if not stream_token:
            return

        await self.handler.disconnect_stream(stream_token)

        if self._stream_opened:
            await self.send_body(body="", more_body=False)

    # Consumer group methods

    async def sse_operation_event(self, event: SSEOperationResultEvent) -> None:
        """Called to send an event to the client."""
        if self._stream_opened:
            await self.send_body(body=event["event"], more_body=True)

    async def sse_stream_close(self, event: SSEStreamCloseEvent) -> None:
        """Called to stop the stream."""
        with suppress(Exception):
            await self.disconnect()
        await aclose_old_connections()
        raise StopConsumer


class SSEOperationConsumer(GraphQLSSESingleConnectionConsumer):
    """
    A consumer handling adding an operation to the event stream for
    GraphQL over Server-Sent Events in Single Connection mode.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.operation: asyncio.Task | None = None
        self._stream_opened: asyncio.Event = asyncio.Event()

    async def dispatch_loop(self, receive: ASGIReceiveCallable) -> None:
        """
        Once the GraphQL operation task is running, monitor the channel layer for cancel messages.
        When the operation task is done, stop the consumer.
        """
        receive_task = asyncio.ensure_future(receive())
        channel_task = asyncio.ensure_future(self.channel_receive())

        wait_for: list[asyncio.Task] = []

        try:
            while True:
                if self.operation is None and receive_task.done():
                    await self.dispatch(receive_task.result())  # type: ignore[arg-type]
                    receive_task = asyncio.ensure_future(receive())

                if channel_task.done():
                    await self.dispatch(channel_task.result())  # type: ignore[arg-type]
                    channel_task = asyncio.ensure_future(self.channel_receive())

                if not receive_task.done():
                    wait_for.append(receive_task)

                if not channel_task.done():
                    wait_for.append(channel_task)

                if self.operation is not None:
                    wait_for.append(self.operation)

                await asyncio.wait(wait_for, return_when=asyncio.FIRST_COMPLETED)

                wait_for.clear()

                if self.operation is not None and self.operation.done():
                    with suppress(BaseException):
                        await self.operation
                    await aclose_old_connections()
                    raise StopConsumer

        finally:
            for task in (receive_task, channel_task):
                if not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    # Implementation

    async def handle(self) -> None:
        stream_token = get_graphql_event_stream_token(self.request)
        if not stream_token:
            raise GraphQLSSEStreamTokenMissingError

        params = await GraphQLRequestParamsParser.run_async(self.request)

        operation_id = str(params.extensions.get("operationId", ""))
        if not operation_id:
            raise GraphQLSSEOperationIdMissingError

        stream_opened = await self.handler.start_operation(stream_token, operation_id)
        if stream_opened:
            self._stream_opened.set()

        self.operation = asyncio.create_task(self.execute_on_stream_open(stream_token, operation_id, params))
        raise ContinueConsumer

    async def disconnect(self) -> None:
        stream_token = get_graphql_event_stream_token(self.request)
        if stream_token:
            await self.handler.disconnect_operation(stream_token)

        if self.operation is not None and not self.operation.done():
            self.operation.cancel()
            with suppress(asyncio.CancelledError):
                await self.operation

    # Helpers

    async def execute_on_stream_open(self, stream_token: str, operation_id: str, params: GraphQLHttpParams) -> None:
        """Wait for the stream to open, then execute the operation."""
        accepted = False
        try:
            try:
                timeout = undine_settings.SSE_OPERATION_STREAM_OPEN_TIMEOUT
                await asyncio.wait_for(self._stream_opened.wait(), timeout=timeout)

            except TimeoutError:
                await self.send_graphql_error_response(error=GraphQLSSEStreamNotOpenError())
                return

            response = HttpResponse(content="", content_type="text/plain; charset=utf-8", status=HTTPStatus.ACCEPTED)
            await self.send_http_response(response=response)
            accepted = True

            await self.handler.execute_operation(stream_token, operation_id, params, self.request)

        except asyncio.CancelledError:
            if not accepted:
                response = HttpResponse(content="", status=HTTPStatus.NO_CONTENT)
                await self.send_http_response(response=response)

        finally:
            await self.handler.finalize_operation(stream_token, operation_id)

    # Consumer group methods

    async def sse_stream_open(self, event: SSEStreamOpenEvent) -> None:
        """Called when the event stream has been opened."""
        self._stream_opened.set()

    async def sse_operation_cancel(self, event: SSEOperationCancelEvent) -> None:
        """Called in an operation consumer to cancel its operation."""
        if self.operation is not None and not self.operation.done():
            self.operation.cancel()


class SSEOperationCancellationConsumer(GraphQLSSESingleConnectionConsumer):
    """
    A consumer handling cancelling an operation from the event stream for
    GraphQL over Server-Sent Events in Single Connection mode.
    """

    async def handle(self) -> None:
        stream_token = get_graphql_event_stream_token(self.request)
        if not stream_token:
            raise GraphQLSSEStreamTokenMissingError

        operation_id = str(self.request.GET.get("operationId", ""))
        if not operation_id:
            raise GraphQLSSEOperationIdMissingError

        await self.handler.cancel_operation(stream_token, operation_id)

        response = HttpResponse(content="", content_type="text/plain; charset=utf-8", status=HTTPStatus.OK)
        await self.send_http_response(response=response)


# SSE (routers)


class GraphQLSSERouter:
    """
    Router that sends GraphQL over Server-Sent Events requests
    to the single connection mode handler when required.
    """

    def __init__(self, django_application: ASGI3Application) -> None:
        self.django_application: ASGI3Application = django_application
        self.sse_application: ASGI3Application = AuthMiddlewareStack(GraphQLSSEOperationRouter())  # type: ignore[arg-type,assignment]

    def __call__(self, scope: HTTPASGIScope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> Awaitable[None]:
        path = scope["path"].removeprefix("/").removesuffix("/")
        graphql_path = undine_settings.GRAPHQL_PATH.removeprefix("/").removesuffix("/")

        if path != graphql_path:
            return self.django_application(scope, receive, send)

        # PUT and DELETE are exclusively single connection mode operations.
        method = scope.get("method", "")
        if method in {"PUT", "DELETE"}:
            return self.sse_application(scope, receive, send)

        # GET/POST with a stream token are single connection mode operations.
        if method in {"GET", "POST"}:
            request = ASGIRequest(scope=scope, body_file=io.BytesIO())
            if get_graphql_event_stream_token(request):  # type: ignore[arg-type]
                return self.sse_application(scope, receive, send)

        # Everything else uses distinct connections mode via Django.
        return self.django_application(scope, receive, send)


class GraphQLSSEOperationRouter:
    """
    Router that sends GraphQL over Server-Sent Events requests
    to the handler responsible for a specific operation.
    """

    def __init__(self) -> None:
        self.stream_reservation_consumer = SSEStreamReservationConsumer.as_asgi()
        self.event_stream_consumer = SSEEventStreamConsumer.as_asgi()
        self.operation_consumer = SSEOperationConsumer.as_asgi()
        self.operation_cancellation_consumer = SSEOperationCancellationConsumer.as_asgi()

    def __call__(self, scope: HTTPASGIScope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> Awaitable[None]:
        request = ASGIRequest(scope=scope, body_file=io.BytesIO())
        response: HttpResponse

        match request.method:
            case "PUT":
                if not any(a.match("text/plain") for a in request.accepted_types):
                    response = HttpUnsupportedContentTypeResponse(supported_types=["text/plain"])
                    return self.send_http_response(send, response=response)

                return self.stream_reservation_consumer(scope, receive, send)

            case "GET" | "POST":
                if any(a.main_type == "text" and a.sub_type == "event-stream" for a in request.accepted_types):
                    return self.event_stream_consumer(scope, receive, send)

                if not any(a.match("application/json") for a in request.accepted_types):
                    response = HttpUnsupportedContentTypeResponse(supported_types=["application/json"])
                    return self.send_http_response(send, response=response)

                return self.operation_consumer(scope, receive, send)

            case "DELETE":
                return self.operation_cancellation_consumer(scope, receive, send)

            case _:
                response = HttpMethodNotAllowedResponse(allowed_methods=["GET", "POST", "PUT", "DELETE"])
                return self.send_http_response(send, response=response)

    @staticmethod
    async def send_http_response(send: ASGISendCallable, /, *, response: HttpResponse) -> None:
        headers = {key.title(): value for key, value in response.headers.items()}
        headers_array = [(bytes(key, "ascii"), bytes(value, "latin1")) for key, value in headers.items()]

        await send(
            HTTPResponseStartEvent(
                type="http.response.start",
                status=response.status_code,
                headers=headers_array,
                trailers=False,
            ),
        )
        await send(
            HTTPResponseBodyEvent(
                type="http.response.body",
                body=response.content,
                more_body=False,
            ),
        )
