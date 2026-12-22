from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

from graphql import (
    GraphQLEnumType,
    ParallelVisitor,
    TypeInfo,
    TypeInfoVisitor,
    ValidationContext,
    ast_from_value,
    visit,
)

from undine.exceptions import GraphQLValidationAbortedError
from undine.gql.types import get_underlying_type
from undine.gql.undine_extensions import get_undine_orderset
from undine.settings import undine_settings
from undine.validation.rules import get_validation_rules

if TYPE_CHECKING:
    from collections.abc import Callable

    from graphql import DocumentNode, GraphQLError, GraphQLInputType, GraphQLSchema, ValueNode

    from undine.typing import DjangoRequestProtocol


def should_hide_suggestions() -> bool:
    if not undine_settings.ALLOW_DID_YOU_MEAN_SUGGESTIONS:
        return True

    # Suggestions could reveal parts of the schema that are hidden from the user.
    schema = undine_settings.SCHEMA
    return bool(schema.extensions.get(undine_settings.VISIBILITY_ACTIVE_EXTENSIONS_KEY, False))


def validate_graphql_document(
    document: DocumentNode,
    variables: dict[str, Any] | None = None,
    request: DjangoRequestProtocol | None = None,
) -> list[GraphQLError]:
    errors: list[GraphQLError] = []

    def on_error(error: GraphQLError) -> None:
        if len(errors) >= undine_settings.MAX_ERRORS:
            errors.append(GraphQLValidationAbortedError())
            raise GraphQLValidationAbortedError

        errors.append(error)

    type_info = TypeInfo(schema=undine_settings.SCHEMA)

    context = UndineValidationContext(
        schema=undine_settings.SCHEMA,
        document=document,
        variables=variables or {},
        request=request,
        type_info=type_info,
        on_error=on_error,
        hide_suggestions=should_hide_suggestions(),
    )

    visitors = [rule(context) for rule in get_validation_rules(inside_request=request is not None)]

    with suppress(GraphQLValidationAbortedError):
        visit(document, TypeInfoVisitor(type_info, ParallelVisitor(visitors)))

    return errors


class UndineValidationContext(ValidationContext):
    """Custom GraphQL validation context class."""

    def __init__(  # noqa: PLR0917
        self,
        schema: GraphQLSchema,
        document: DocumentNode,
        variables: dict[str, Any],
        request: DjangoRequestProtocol | None,
        type_info: TypeInfo,
        on_error: Callable[[GraphQLError], None],
        *,
        hide_suggestions: bool = False,
    ) -> None:
        super().__init__(
            schema=schema,
            ast=document,
            type_info=type_info,
            on_error=on_error,
            hide_suggestions=hide_suggestions,
        )
        self.variables = variables
        self.request = request

    def variable_as_ast(self, variable: str, type_: GraphQLInputType) -> ValueNode | None:
        """Get the AST for the given variable."""
        value = self.variables.get(variable)
        if value is None:
            return None

        # If the variable is for an `OrderSet`, we need to convert the value to the python enum value.
        plain_type = get_underlying_type(type_)
        if isinstance(plain_type, GraphQLEnumType) and get_undine_orderset(plain_type) is not None:
            try:
                if isinstance(value, str):
                    value = plain_type.values[value].value
                elif isinstance(value, list) and all(isinstance(item, str) for item in value):
                    value = [plain_type.values[item].value for item in value]
                else:
                    return None
            except Exception:  # noqa: BLE001
                return None

        try:
            return ast_from_value(value, type_)
        except Exception:  # noqa: BLE001
            return None
