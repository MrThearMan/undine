from __future__ import annotations

from typing import Any, NamedTuple

import pytest
from django.db.models import Avg, Count, F, Max, Min, OrderBy, OuterRef, Q, Subquery, Sum
from django.db.models.expressions import ResolvedOuterRef
from django.db.models.functions import Now

from example_project.app.models import Person, Task
from tests.helpers import parametrize_helper
from undine.converters import extend_expression


class Params(NamedTuple):
    input_value: Any
    field_name: str
    output_value: Any


@pytest.mark.parametrize(
    **parametrize_helper({
        "F": Params(
            input_value=F("name"),
            field_name="report",
            output_value=F("report__name"),
        ),
        "Q value": Params(
            input_value=Q(name__exact="foo"),
            field_name="report",
            output_value=Q(report__name__exact="foo"),
        ),
        "Q expression": Params(
            input_value=Q(name__exact=Now()),
            field_name="report",
            output_value=Q(report__name__exact=Now()),
        ),
        "Q multiple": Params(
            input_value=Q(name__in=Now(), name__exact="foo"),
            field_name="report",
            output_value=Q(report__name__in=Now(), report__name__exact="foo"),
        ),
        "Q inner": Params(
            input_value=Q(Q(name__in=Now()) | Q(name__exact="foo")),
            field_name="report",
            output_value=Q(Q(report__name__in=Now()) | Q(report__name__exact="foo")),
        ),
        "Q outer ref": Params(
            input_value=Q(name__exact=OuterRef("name")),
            field_name="report",
            output_value=Q(report__name__exact=OuterRef("name")),
        ),
        "outer ref": Params(
            input_value=OuterRef("name"),
            field_name="report",
            output_value=OuterRef("name"),
        ),
        "expression": Params(
            input_value=OrderBy(F("name")),
            field_name="report",
            output_value=OrderBy(F("report__name")),
        ),
    }),
)
def test_converters__extend_expression(input_value, field_name, output_value) -> None:
    assert repr(extend_expression(input_value, field_name=field_name)) == repr(output_value)


@pytest.mark.parametrize(
    **parametrize_helper({
        f"{aggregate.__name__} {case}": Params(
            input_value=aggregate("points", filter=condition),
            field_name="tasks",
            output_value=aggregate("tasks__points", filter=expected_condition),
        )
        for aggregate in (Count, Sum, Avg, Min, Max)
        for case, condition, expected_condition in (
            ("unfiltered", None, None),
            ("filtered", Q(points__gt=0), Q(tasks__points__gt=0)),
        )
    }),
)
def test_converters__extend_expression__aggregate(input_value, field_name, output_value) -> None:
    result = extend_expression(input_value, field_name=field_name)
    actual = Person.objects.annotate(total=result)
    expected = Person.objects.annotate(total=output_value)

    assert actual.query.sql_with_params() == expected.query.sql_with_params()


def test_converters__extend_expression__subquery() -> None:
    input_value = Subquery(Task.objects.filter(pk=OuterRef("task")))
    field_name = "report"
    sq = extend_expression(input_value, field_name=field_name)

    condition = sq.query.where.children[0]
    assert isinstance(condition.rhs, ResolvedOuterRef)
    assert condition.rhs.name == "report__task"


def test_converters__extend_expression__subquery__annotation() -> None:
    queryset = Task.objects.annotate(outer_name=OuterRef("name"), assignee_count=Count("assignees"))
    input_value = Subquery(queryset.values("outer_name"))
    field_name = "report"
    sq = extend_expression(input_value, field_name=field_name)

    outer_name = sq.query.annotations["outer_name"]
    assert isinstance(outer_name, ResolvedOuterRef)
    assert outer_name.name == "report__name"

    assignee_count = sq.query.annotations["assignee_count"]
    assert repr(assignee_count) == repr(queryset.query.annotations["assignee_count"])


def test_converters__extend_expression__subquery__does_not_change_original() -> None:
    input_value = Subquery(Task.objects.annotate(outer_name=OuterRef("name")).values("outer_name"))
    extend_expression(input_value, field_name="report")

    outer_name = input_value.query.annotations["outer_name"]
    assert outer_name.name == "name"
