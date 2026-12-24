from __future__ import annotations

from collections.abc import Hashable
from typing import TYPE_CHECKING, Any, TypeGuard

from graphql import (
    FieldNode,
    GraphQLEnumType,
    GraphQLInputObjectType,
    GraphQLInterfaceType,
    GraphQLNonNull,
    GraphQLObjectType,
    GraphQLScalarType,
    GraphQLUnionType,
    Undefined,
    get_nullable_type,
    is_composite_type,
    is_list_type,
)

if TYPE_CHECKING:
    from graphql import GraphQLInputType, GraphQLList, GraphQLOutputType, GraphQLWrappingType, SelectionNode


__all__ = [
    "get_underlying_type",
    "is_list_of_composite_type",
    "non_null",
]


def get_underlying_type[
    T: GraphQLObjectType
    | GraphQLInterfaceType
    | GraphQLUnionType
    | GraphQLEnumType
    | GraphQLScalarType
    | GraphQLInputObjectType
](
    gql_type: (
        T
        | GraphQLList[T]
        | GraphQLList[GraphQLNonNull[T]]
        | GraphQLNonNull[T]
        | GraphQLNonNull[GraphQLList[T]]
        | GraphQLNonNull[GraphQLList[GraphQLNonNull[T]]]
        | GraphQLWrappingType[T]
    ),
) -> T:
    while hasattr(gql_type, "of_type"):
        gql_type = gql_type.of_type
    return gql_type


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
