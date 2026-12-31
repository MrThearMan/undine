from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from django.db.models import Avg, Count, F, Max, Min, OrderBy, OuterRef, Q, Subquery, Sum
from django.db.models.expressions import ResolvedOuterRef
from django.db.models.functions import Now

from example_project.app.models import Person, Task
from tests.helpers import parametrize_helper
from tests.test_converters.helpers import (
    nested_lookup_outer_reference_queryset,
    nested_outer_reference_queryset,
    shared_outer_reference_queryset,
)
from undine.converters import extend_expression

if TYPE_CHECKING:
    from collections.abc import Callable


class Params(NamedTuple):
    input_value: Any
    field_name: str
    output_value: Any


class NestedParams(NamedTuple):
    build_queryset: Callable[..., Any]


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
        "resolved outer ref": Params(
            input_value=ResolvedOuterRef("name"),
            field_name="report",
            output_value=ResolvedOuterRef("name"),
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
    result = extend_expression(input_value, field_name=field_name)

    condition = result.query.where.children[0]
    assert isinstance(condition.rhs, ResolvedOuterRef)
    assert condition.rhs.name == "report__task"


def test_converters__extend_expression__subquery__annotation() -> None:
    # The aggregate has an empty filter slot, which the rewrite must keep as it is.
    queryset = Person.objects.annotate(outer_name=OuterRef("name"), task_count=Count("tasks"))
    values_queryset = queryset.values("outer_name")
    input_value = Subquery(values_queryset)
    result = extend_expression(input_value, field_name="project")

    expected_queryset = Person.objects.annotate(outer_name=OuterRef("project__name"), task_count=Count("tasks"))
    expected_values_queryset = expected_queryset.values("outer_name")
    expected_value = Subquery(expected_values_queryset)

    actual = Task.objects.annotate(value=result)
    expected = Task.objects.annotate(value=expected_value)

    actual_sql = actual.query.sql_with_params()
    expected_sql = expected.query.sql_with_params()
    assert actual_sql == expected_sql


def test_converters__extend_expression__subquery__shared_outer_reference() -> None:
    # Each shared node must get the prefix only once.
    input_queryset = shared_outer_reference_queryset(outer_reference=OuterRef("name"))
    input_value = Subquery(input_queryset)
    result = extend_expression(input_value, field_name="project")

    expected_queryset = shared_outer_reference_queryset(outer_reference=OuterRef("project__name"))
    expected_value = Subquery(expected_queryset)

    actual = Task.objects.annotate(value=result)
    expected = Task.objects.annotate(value=expected_value)

    actual_sql = actual.query.sql_with_params()
    expected_sql = expected.query.sql_with_params()
    assert actual_sql == expected_sql


@pytest.mark.parametrize(
    **parametrize_helper({
        "exists": NestedParams(build_queryset=nested_outer_reference_queryset),
        "lookup": NestedParams(build_queryset=nested_lookup_outer_reference_queryset),
    }),
)
def test_converters__extend_expression__subquery__nested_subquery(build_queryset) -> None:
    input_queryset = build_queryset(outer_reference=OuterRef(OuterRef("name")))
    input_value = Subquery(input_queryset)
    result = extend_expression(input_value, field_name="project")

    expected_queryset = build_queryset(outer_reference=OuterRef(OuterRef("project__name")))
    expected_value = Subquery(expected_queryset)

    actual = Task.objects.annotate(value=result)
    expected = Task.objects.annotate(value=expected_value)

    actual_sql = actual.query.sql_with_params()
    expected_sql = expected.query.sql_with_params()
    assert actual_sql == expected_sql


def test_converters__extend_expression__subquery__reference_past_extended_query() -> None:
    queryset = Person.objects.annotate(outer_name=OuterRef(OuterRef("name")))
    values_queryset = queryset.values("outer_name")
    input_value = Subquery(values_queryset)
    result = extend_expression(input_value, field_name="project")

    outer_name = result.query.annotations["outer_name"]
    assert isinstance(outer_name, OuterRef)
    assert outer_name.name == "name"


def test_converters__extend_expression__subquery__does_not_change_original() -> None:
    queryset = Task.objects.annotate(outer_name=OuterRef("name")).filter(pk=OuterRef("task"))
    values_queryset = queryset.values("outer_name")
    input_value = Subquery(values_queryset)
    extend_expression(input_value, field_name="report")

    outer_name = input_value.query.annotations["outer_name"]
    assert isinstance(outer_name, ResolvedOuterRef)
    assert outer_name.name == "name"

    condition = input_value.query.where.children[0]
    assert isinstance(condition.rhs, ResolvedOuterRef)
    assert condition.rhs.name == "task"
