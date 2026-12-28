from __future__ import annotations

from collections.abc import Hashable
from typing import TYPE_CHECKING, Any, TypeGuard, overload

from graphql import (
    FieldNode,
    GraphQLNonNull,
    Undefined,
    get_named_type,
    get_nullable_type,
    is_composite_type,
    is_list_type,
)

if TYPE_CHECKING:
    from graphql import (
        GraphQLInputType,
        GraphQLNamedInputType,
        GraphQLNamedOutputType,
        GraphQLNamedType,
        GraphQLOutputType,
        GraphQLType,
        SelectionNode,
    )


__all__ = [
    "get_underlying_type",
    "is_list_of_composite_type",
    "non_null",
]


# Scalars and enums are both input and output types, so the overloads always overlap.
@overload
def get_underlying_type(gql_type: GraphQLInputType) -> GraphQLNamedInputType: ...  # type: ignore[overload-overlap]


@overload
def get_underlying_type(gql_type: GraphQLOutputType) -> GraphQLNamedOutputType: ...


def get_underlying_type(gql_type: GraphQLType) -> GraphQLNamedType:
    return get_named_type(gql_type)


def is_list_of_composite_type(field_type: GraphQLOutputType) -> bool:
    """Does the given type contain a list of object, interface, or union types?"""
    nullable_type = get_nullable_type(field_type)  # type: ignore[arg-type]
    if not is_list_type(nullable_type):
        return False

    underlying_type = get_underlying_type(nullable_type)
    return is_composite_type(underlying_type)


def is_typename_metafield(field_node: SelectionNode) -> TypeGuard[FieldNode]:
    if not isinstance(field_node, FieldNode):
        return False
    return field_node.name.value.lower() == "__typename"


def is_non_null_default_value(default_value: Any) -> bool:
    return not isinstance(default_value, Hashable) or default_value not in {Undefined, None}


def non_null(graphql_type: GraphQLInputType | GraphQLOutputType) -> GraphQLInputType | GraphQLOutputType:
    """Wrap the given GraphQL type in a non-null type, unless it's non-null already."""
    if isinstance(graphql_type, GraphQLNonNull):
        return graphql_type
    # mypy doesn't treat a non-null of the combined input and output types as either of them.
    return GraphQLNonNull(graphql_type)  # type: ignore[return-value]
