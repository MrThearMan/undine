from __future__ import annotations

import pytest
from graphql import DocumentNode, OperationDefinitionNode, OperationType, parse

from undine.exceptions import (
    GraphQLRequestMultipleOperationsNoOperationNameError,
    GraphQLRequestNoOperationError,
    GraphQLRequestOperationNotFoundError,
)
from undine.gql.document import (
    get_fragment_definitions,
    get_operation_definition,
    get_operation_type,
    is_atomic_mutation,
)


def test_get_operation_definition__no_operations() -> None:
    doc = DocumentNode(definitions=[])
    with pytest.raises(GraphQLRequestNoOperationError):
        get_operation_definition(doc, None)


def test_get_operation_definition__single_operation() -> None:
    doc = parse("{ field }")
    result = get_operation_definition(doc, None)
    assert isinstance(result, OperationDefinitionNode)


def test_get_operation_definition__multiple_no_name() -> None:
    doc = parse("query A { field } query B { other }")
    with pytest.raises(GraphQLRequestMultipleOperationsNoOperationNameError):
        get_operation_definition(doc, None)


def test_get_operation_definition__multiple_with_name() -> None:
    doc = parse("query A { field } query B { other }")
    result = get_operation_definition(doc, "B")
    assert result.name.value == "B"


def test_get_operation_definition__name_not_found() -> None:
    doc = parse("query A { field } query B { other }")
    with pytest.raises(GraphQLRequestOperationNotFoundError):
        get_operation_definition(doc, "C")


def test_get_fragment_definitions() -> None:
    doc = parse("fragment F on Task { id } { ...F }")
    result = get_fragment_definitions(doc)
    assert "F" in result


def test_get_operation_type() -> None:
    doc = parse("query { field }")
    result = get_operation_type(doc, None)
    assert result == OperationType.QUERY


def test_is_atomic_mutation__not_mutation() -> None:
    doc = parse("query { field }")
    op = doc.definitions[0]
    assert is_atomic_mutation(op) is False


def test_is_atomic_mutation__mutation_no_atomic() -> None:
    doc = parse("mutation { field }")
    op = doc.definitions[0]
    assert is_atomic_mutation(op) is False


def test_is_atomic_mutation__mutation_with_atomic() -> None:
    doc = parse("mutation @atomic { field }")
    op = doc.definitions[0]
    assert is_atomic_mutation(op) is True
