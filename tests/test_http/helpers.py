from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from graphql import (
    GraphQLArgument,
    GraphQLError,
    GraphQLField,
    GraphQLInt,
    GraphQLNonNull,
    GraphQLObjectType,
    GraphQLSchema,
    GraphQLString,
)

from undine.http.views import graphql_view_async, graphql_view_sync

if TYPE_CHECKING:
    from django.http import StreamingHttpResponse

    from tests.helpers import MockRequest
    from undine.typing import DjangoResponseProtocol, GQLInfo


def greeting_resolver(obj: Any, info: GQLInfo) -> str:
    return "Hello, World!"


def failing_resolver(obj: Any, info: GQLInfo) -> str:
    msg = "Failed."
    raise GraphQLError(msg)


request_error_schema = GraphQLSchema(
    query=GraphQLObjectType(
        "Query",
        fields={
            "hello": GraphQLField(
                GraphQLString,
                args={"value": GraphQLArgument(GraphQLInt)},
                resolve=greeting_resolver,
            ),
            "fail": GraphQLField(GraphQLNonNull(GraphQLString), resolve=failing_resolver),
        },
    ),
    mutation=GraphQLObjectType(
        "Mutation",
        fields={"hello": GraphQLField(GraphQLString, resolve=greeting_resolver)},
    ),
    subscription=GraphQLObjectType(
        "Subscription",
        fields={"hello": GraphQLField(GraphQLString, resolve=greeting_resolver)},
    ),
)


def call_graphql_view(request: MockRequest, *, is_async: bool) -> DjangoResponseProtocol:
    """Call the sync or the async GraphQL view with the given request."""
    if is_async:
        return asyncio.run(graphql_view_async(request))  # type: ignore[arg-type]
    return graphql_view_sync(request)  # type: ignore[arg-type]


async def read_streaming_response(response: StreamingHttpResponse, *, count: int) -> list[bytes]:
    """Read the given number of chunks from the streaming response, then close it."""
    stream = aiter(response.streaming_content)
    chunks = [await anext(stream) for _ in range(count)]  # type: ignore[call-overload]
    await stream.aclose()  # type: ignore[attr-defined]
    return chunks
