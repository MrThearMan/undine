from __future__ import annotations

from typing import Any, NamedTuple

import pytest
from django.db.models import CASCADE, CharField, ForeignKey, ManyToOneRel

from example_project.app.models import Task
from tests.helpers import parametrize_helper
from undine import GQLInfo, Input, MutationType, QueryType
from undine.converters import is_input_hidden
from undine.converters.refs import TypeRef


class Params(NamedTuple):
    value: Any
    expected: bool


@pytest.mark.parametrize(
    **parametrize_helper({
        "model field": Params(
            value=CharField(max_length=255),
            expected=False,
        ),
        "hidden field": Params(
            value=ManyToOneRel(ForeignKey(to="", on_delete=CASCADE), to="", field_name="", related_name="+"),
            expected=True,
        ),
        "type ref": Params(
            value=TypeRef(int),
            expected=False,
        ),
    }),
)
def test_is_input_only(value, expected) -> None:
    assert is_input_hidden(value) is expected


def test_is_input_only__model() -> None:
    class TaskCreateMutation(MutationType[Task]):
        project = Input()

    result = is_input_hidden(Task, caller=TaskCreateMutation.project)
    assert result is False


def test_is_input_only__function__no_input() -> None:
    def func(root: Any, info: GQLInfo) -> str: ...

    assert is_input_hidden(func) is True


def test_is_input_only__function__has_input() -> None:
    def func(root: Any, info: GQLInfo, value: str) -> str: ...

    assert is_input_hidden(func) is False


def test_is_input_only__mutation_type() -> None:
    class TaskType(QueryType[Task]): ...

    class TaskCreateMutation(MutationType[Task]): ...

    assert is_input_hidden(TaskCreateMutation) is False


def test_is_input_hidden__model__field_not_found() -> None:
    class TaskCreateMutation(MutationType[Task]):
        nonexistent = Input(Task)

    result = is_input_hidden(Task, caller=TaskCreateMutation.nonexistent)
    assert result is False
