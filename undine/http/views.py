from __future__ import annotations

from typing import TYPE_CHECKING

from django.http import StreamingHttpResponse
from graphql import GraphQLError

from undine.exceptions import GraphQLErrorGroup
from undine.execution import execute_graphql_http_async, execute_graphql_http_sync
from undine.gql.errors import get_request_error_result
from undine.http.content_negotiation import require_graphql_request_async, require_graphql_request_sync
from undine.http.params import GraphQLRequestParamsParser
from undine.http.request import get_http_version
from undine.http.responses import HttpEventSourcingNotAllowedResponse, graphql_result_response
from undine.settings import undine_settings
from undine.transport.multipart_mixed import (
    execute_graphql_multipart_mixed,
    result_to_multipart_mixed_response,
    with_multipart_mixed_heartbeat,
)
from undine.transport.sse.distinct_connections import execute_graphql_sse_dc, result_to_sse_dc, with_keep_alive_dc

if TYPE_CHECKING:
    from collections.abc import AsyncIterable

    from django.http.response import ResponseHeaders
    from graphql import ExecutionResult

    from undine.typing import DjangoRequestProtocol, DjangoResponseProtocol

__all__ = [
    "graphql_view_async",
    "graphql_view_sync",
]


@require_graphql_request_sync
def graphql_view_sync(request: DjangoRequestProtocol) -> DjangoResponseProtocol:
    """A sync view for GraphQL requests."""
    result: ExecutionResult
    try:
        params = GraphQLRequestParamsParser.run(request)
    except (GraphQLError, GraphQLErrorGroup) as error:
        result = get_request_error_result(error)
    else:
        result = execute_graphql_http_sync(params, request)

    return graphql_result_response(
        result,
        content_type=request.response_content_type,
        headers=request.response_headers,
    )


@require_graphql_request_async
async def graphql_view_async(request: DjangoRequestProtocol) -> DjangoResponseProtocol:
    """An async view for GraphQL requests."""
    if request.response_content_type.match("text/event-stream"):
        return await _handle_event_stream(request)

    if request.response_content_type.match("multipart/mixed; boundary=graphql; subscriptionSpec=1.0"):
        return await _handle_multipart_mixed(request)

    if request.response_content_type.match("multipart/mixed; boundary=graphql"):
        return await _handle_incremental(request)

    result: ExecutionResult
    try:
        params = await GraphQLRequestParamsParser.run_async(request)
    except (GraphQLError, GraphQLErrorGroup) as error:
        result = get_request_error_result(error)
    else:
        result = await execute_graphql_http_async(params, request)  # type: ignore[assignment]

    return graphql_result_response(
        result,
        content_type=request.response_content_type,
        headers=request.response_headers,
    )


async def _handle_event_stream(request: DjangoRequestProtocol) -> DjangoResponseProtocol:
    # Single connection mode is handled by Channels integration.
    if get_http_version(request) < (2, 0) and not undine_settings.USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1:
        return HttpEventSourcingNotAllowedResponse()

    try:
        params = await GraphQLRequestParamsParser.run_async(request)
    except (GraphQLError, GraphQLErrorGroup) as error:
        result = get_request_error_result(error)
        event_stream = result_to_sse_dc(result)
    else:
        event_stream = execute_graphql_sse_dc(params=params, request=request)

    stream: AsyncIterable[str] = (event.encode() async for event in with_keep_alive_dc(event_stream))

    headers = request.response_headers.copy()
    _set_streaming_headers(request, headers)

    return StreamingHttpResponse(stream, headers=headers)


async def _handle_multipart_mixed(request: DjangoRequestProtocol) -> DjangoResponseProtocol:
    try:
        params = await GraphQLRequestParamsParser.run_async(request)
    except (GraphQLError, GraphQLErrorGroup) as error:
        result = get_request_error_result(error)
        event_stream = result_to_multipart_mixed_response(result)
    else:
        event_stream = execute_graphql_multipart_mixed(params, request)

    stream: AsyncIterable[str] = (event.encode() async for event in with_multipart_mixed_heartbeat(event_stream))

    headers = request.response_headers.copy()
    _set_streaming_headers(request, headers)

    return StreamingHttpResponse(stream, headers=headers)


async def _handle_incremental(request: DjangoRequestProtocol) -> DjangoResponseProtocol:
    from undine.transport.incremental import (  # noqa: PLC0415
        execute_graphql_incremental,
        result_to_incremental_response,
        with_incremental_stream_heartbeat,
    )

    try:
        params = await GraphQLRequestParamsParser.run_async(request)
    except (GraphQLError, GraphQLErrorGroup) as error:
        result = get_request_error_result(error)
        event_stream = result_to_incremental_response(result)
    else:
        event_stream = execute_graphql_incremental(params, request)

    stream: AsyncIterable[str] = (event.encode() async for event in with_incremental_stream_heartbeat(event_stream))

    headers = request.response_headers.copy()
    _set_streaming_headers(request, headers)

    return StreamingHttpResponse(stream, headers=headers)


def _set_streaming_headers(request: DjangoRequestProtocol, headers: ResponseHeaders) -> None:
    """Set the common response headers for a streaming GraphQL response."""
    # 'Connection' is a hop-by-hop header, which is prohibited in HTTP/2 and later.
    # See: https://datatracker.ietf.org/doc/html/rfc9113#section-8.2.2
    if get_http_version(request) < (2, 0):
        headers["Connection"] = "keep-alive"

    headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    headers["Content-Type"] = str(request.response_content_type)
    headers.pop("Content-Length", None)
