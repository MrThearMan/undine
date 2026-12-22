from __future__ import annotations

from graphql import parse

from example_project.app.models import Task
from undine.optimizer.ast_walker import is_relation_id, should_skip_node


def test_should_skip_node__skip_true() -> None:
    doc = parse("{ field @skip(if: true) }")
    field_node = doc.definitions[0].selection_set.selections[0]
    assert should_skip_node(field_node, {}) is True


def test_should_skip_node__include_false() -> None:
    doc = parse("{ field @include(if: false) }")
    field_node = doc.definitions[0].selection_set.selections[0]
    assert should_skip_node(field_node, {}) is True


def test_should_skip_node__no_directives() -> None:
    doc = parse("{ field }")
    field_node = doc.definitions[0].selection_set.selections[0]
    assert should_skip_node(field_node, {}) is False


def test_is_relation_id__true() -> None:
    field = Task._meta.get_field("project")
    field_node = parse("{ projectId }").definitions[0].selection_set.selections[0]
    assert is_relation_id(field, field_node) is True


def test_is_relation_id__false__not_fk() -> None:

    field = Task._meta.get_field("name")
    field_node = parse("{ name }").definitions[0].selection_set.selections[0]
    assert is_relation_id(field, field_node) is False
