from __future__ import annotations

from typing import TYPE_CHECKING

from graphql import FragmentDefinitionNode, OperationDefinitionNode, OperationType

from undine.exceptions import (
    GraphQLRequestMultipleOperationsNoOperationNameError,
    GraphQLRequestNoOperationError,
    GraphQLRequestOperationNotFoundError,
)

if TYPE_CHECKING:
    from graphql import DocumentNode


__all__ = [
    "get_fragment_definitions",
    "get_operation_definition",
    "get_operation_type",
    "is_atomic_mutation",
]


def get_operation_definition(document: DocumentNode, operation_name: str | None) -> OperationDefinitionNode:
    operation_definitions: list[OperationDefinitionNode] = [
        definition_node
        for definition_node in document.definitions
        if isinstance(definition_node, OperationDefinitionNode)
    ]

    if len(operation_definitions) == 0:
        raise GraphQLRequestNoOperationError

    if len(operation_definitions) == 1:
        return operation_definitions[0]

    if operation_name is None:
        raise GraphQLRequestMultipleOperationsNoOperationNameError

    for definition in operation_definitions:
        if definition.name is not None and definition.name.value == operation_name:
            return definition

    raise GraphQLRequestOperationNotFoundError(operation_name=operation_name)


def get_fragment_definitions(document: DocumentNode) -> dict[str, FragmentDefinitionNode]:
    return {
        definition.name.value: definition
        for definition in document.definitions
        if isinstance(definition, FragmentDefinitionNode)
    }


def get_operation_type(document: DocumentNode, operation_name: str | None) -> OperationType:
    operation_definition = get_operation_definition(document, operation_name)
    return operation_definition.operation


def is_atomic_mutation(operation: OperationDefinitionNode) -> bool:
    """Check if the current operation is an atomic mutation."""
    if operation.operation != OperationType.MUTATION:
        return False

    # Note: String "atomic" is from `GraphQLAtomicDirective.name` but don't import that here just for that
    return "atomic" in {directive.name.value for directive in operation.directives or ()}
