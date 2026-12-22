from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

from graphql import NoSchemaIntrospectionCustomRule, specified_rules

from undine.settings import undine_settings
from undine.typing import DjangoRequestProtocol
from undine.validation.max_alias_count import MaxAliasCountRule
from undine.validation.max_complexity_rule import MaxComplexityRule
from undine.validation.max_directive_count import MaxDirectiveCountRule
from undine.validation.max_list_nesting_depth import MaxListNestingDepthRule
from undine.visibility.validation_rule import VisibilityRule

if TYPE_CHECKING:
    from graphql import ASTValidationRule


__all__ = [
    "DjangoRequestProtocol",
    "get_validation_rules",
]


def get_validation_rules(*, inside_request: bool = False) -> tuple[type[ASTValidationRule], ...]:
    """Get the GraphQL validation rules based on project current settings."""
    schema = undine_settings.SCHEMA
    visibility_active = bool(schema.extensions.get(undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY, False))
    visibility_enabled = inside_request and visibility_active
    return tuple(
        itertools.chain(
            specified_rules,
            [MaxAliasCountRule, MaxDirectiveCountRule, MaxComplexityRule, MaxListNestingDepthRule],
            [] if not visibility_enabled else [VisibilityRule],
            [] if undine_settings.ALLOW_INTROSPECTION_QUERIES else [NoSchemaIntrospectionCustomRule],
            undine_settings.ADDITIONAL_VALIDATION_RULES,
        )
    )
