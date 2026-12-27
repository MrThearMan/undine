from __future__ import annotations

from typing import TYPE_CHECKING, TypeGuard

from graphql import GraphQLBoolean, GraphQLField, GraphQLNonNull, GraphQLObjectType, GraphQLString

from undine.core.reflection import is_subclass
from undine.gql.type_registry import get_or_create_graphql_object_type
from undine.query.interface_type import InterfaceType
from undine.query.query_type import QueryType
from undine.query.union_type import UnionType
from undine.settings import undine_settings

from .pagination import CursorPaginationHandler

if TYPE_CHECKING:
    from graphql import GraphQLOutputType


__all__ = [
    "Connection",
    "PageInfoType",
    "is_connection",
    "is_edge",
    "is_page_info",
]


class Connection:
    """A wrapper for paginating a `QueryType` using Relay Connections."""

    def __init__(
        self,
        ref: type[QueryType | UnionType | InterfaceType],
        /,
        *,
        page_size: int | None = undine_settings.PAGINATION_PAGE_SIZE,
        pagination_handler: type[CursorPaginationHandler] = CursorPaginationHandler,
        description: str | None = None,
    ) -> None:
        """
        Create a new Connection.

        :param ref: The `QueryType`, `UnionType`, or `InterfaceType` to use.
        :param page_size: Maximum number of items to return in a page. No limit if `None`.
        :param pagination_handler: Handler to use for pagination.
        :param description: Description for the created GraphQL type.
        """
        self.query_type: type[QueryType] | None = ref if is_subclass(ref, QueryType) else None
        self.union_type: type[UnionType] | None = ref if is_subclass(ref, UnionType) else None
        self.interface_type: type[InterfaceType] | None = ref if is_subclass(ref, InterfaceType) else None

        self.page_size = page_size
        self.pagination_handler = pagination_handler
        self.description = description


PageInfoType = get_or_create_graphql_object_type(
    name="PageInfo",
    description="Information about the current state of the pagination.",
    fields={
        "hasNextPage": GraphQLField(
            GraphQLNonNull(GraphQLBoolean),
            description="Are there more items after the current page?",
        ),
        "hasPreviousPage": GraphQLField(
            GraphQLNonNull(GraphQLBoolean),
            description="Are there more items before the current page?",
        ),
        "startCursor": GraphQLField(
            GraphQLString,  # null if no results
            description=(
                "Value of the first cursor in the current page. "
                "Use as the value for the `before` argument to paginate backwards."
            ),
        ),
        "endCursor": GraphQLField(
            GraphQLString,  # null if no results
            description=(
                "Value of the last cursor in the current page. "
                "Use as the value for the `after` argument to paginate forwards."
            ),
        ),
    },
)


def is_connection(field_type: GraphQLOutputType) -> TypeGuard[GraphQLObjectType]:
    return (
        isinstance(field_type, GraphQLObjectType)
        and field_type.name.endswith("Connection")
        and "pageInfo" in field_type.fields
        and "edges" in field_type.fields
    )


def is_edge(field_type: GraphQLOutputType) -> TypeGuard[GraphQLObjectType]:
    return (
        isinstance(field_type, GraphQLObjectType)
        and field_type.name.endswith("Edge")
        and "cursor" in field_type.fields
        and "node" in field_type.fields
    )


def is_page_info(field_type: GraphQLOutputType) -> TypeGuard[GraphQLObjectType]:
    return (
        isinstance(field_type, GraphQLObjectType)
        and field_type.name == "PageInfo"
        and "hasNextPage" in field_type.fields
        and "hasPreviousPage" in field_type.fields
        and "startCursor" in field_type.fields
        and "endCursor" in field_type.fields
    )
