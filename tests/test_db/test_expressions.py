from __future__ import annotations

import pytest
from django.db.models import F, Value
from django.db.models.functions import Upper

from example_project.app.models import Task
from undine.db.expressions import SubqueryCount, determine_output_field
from undine.exceptions import ExpressionMultipleOutputFieldError, ExpressionNoOutputFieldError

pytestmark = [
    pytest.mark.django_db,
]


def test_determine_output_field() -> None:
    expression = Upper("name")
    output_field = determine_output_field(expression, model=Task)
    assert output_field.__class__.__name__ == "CharField"


def test_determine_output_field__sub_expressions() -> None:
    # ExpressionWrapper without output_field at creation time but with sub-expressions
    # that have output_field
    inner = Value(1)
    expr = inner + Value(2)
    output_field = determine_output_field(expr, model=Task)
    assert output_field is not None


def test_determine_output_field__with_f_expression() -> None:
    # Use a combination expression where one sub-expr is F
    class ExprWithoutOutputField:
        def get_source_expressions(self):
            return [F("name")]

    expr = ExprWithoutOutputField()
    output_field = determine_output_field(expr, model=Task)
    assert output_field is not None


def test_determine_output_field__sub_expr_no_output_field_no_f() -> None:
    class UnknownExpr:
        pass

    class ExprWithUnknownSource:
        def get_source_expressions(self):
            return [UnknownExpr()]

    expr = ExprWithUnknownSource()
    # This should skip the expr since it has no output_field and is not F
    # ExpressionNoOutputFieldError since no fields collected
    with pytest.raises(Exception):  # noqa: PT011,B017
        determine_output_field(expr, model=Task)


def test_determine_output_field__no_output_fields() -> None:
    class ExprWithNoSources:
        def get_source_expressions(self):
            return []

    expr = ExprWithNoSources()
    with pytest.raises(ExpressionNoOutputFieldError):
        determine_output_field(expr, model=Task)


def test_determine_output_field__multiple_output_fields() -> None:
    class ExprWithMultipleSources:
        def get_source_expressions(self):
            return [Value("text"), Value(1)]

    expr = ExprWithMultipleSources()
    with pytest.raises(ExpressionMultipleOutputFieldError):
        determine_output_field(expr, model=Task)


def test_subquery_count__repr__exception() -> None:
    qs = Task.objects.all()
    sq = SubqueryCount(qs)

    class BrokenQuery:
        def __str__(self):
            msg = "broken"
            raise ValueError(msg)

    sq.query = BrokenQuery()
    result = repr(sq)
    assert "<subquery>" in result
