from __future__ import annotations

from typing import TYPE_CHECKING

from undine.settings import undine_settings
from undine.visibility.checks import schema_uses_visibility

if TYPE_CHECKING:
    from graphql import GraphQLSchema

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
