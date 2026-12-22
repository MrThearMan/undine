from __future__ import annotations

from typing import TYPE_CHECKING

from undine.settings import undine_settings
from undine.visibility.checks import schema_uses_visibility

if TYPE_CHECKING:
    from graphql import GraphQLSchema

    from undine.calculation import CalculationArgument
    from undine.directives import Directive, DirectiveArgument
    from undine.entrypoint import Entrypoint, RootType
    from undine.federation import FederationField, FederationType
    from undine.filtering import Filter, FilterSet
    from undine.interface import InterfaceField, InterfaceType
    from undine.mutation.mutation_type import Input, MutationType
    from undine.ordering import Order, OrderSet
    from undine.query import Field, QueryType
    from undine.union import UnionType

    type VisibilityMember = (
        CalculationArgument
        | DirectiveArgument
        | Entrypoint
        | FederationField
        | Field
        | Filter
        | Input
        | InterfaceField
        | Order
    )
    type VisibilityClass = type[
        RootType
        | QueryType
        | MutationType
        | InterfaceType
        | UnionType
        | FilterSet
        | OrderSet
        | Directive
        | FederationType
    ]

__all__ = [
    "apply_visibility",
]


def apply_visibility(schema: GraphQLSchema) -> bool:
    if not schema_uses_visibility(schema):
        schema.extensions[undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY] = False
        return False

    schema.extensions[undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY] = True

    from undine.visibility.introspection import patch_introspection_schema  # noqa: PLC0415

    patch_introspection_schema()
    return True
