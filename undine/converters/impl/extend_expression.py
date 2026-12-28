from __future__ import annotations

from copy import deepcopy
from typing import Any

from django.db.models import Expression, F, OuterRef, Q, Subquery
from django.db.models.constants import LOOKUP_SEP
from django.db.models.expressions import ResolvedOuterRef

from undine.converters import extend_expression


@extend_expression.register
def _(expression: F, **kwargs: Any) -> F:
    field_name: str = kwargs["field_name"]
    expression = deepcopy(expression)
    expression.name = f"{field_name}{LOOKUP_SEP}{expression.name}"
    return expression


@extend_expression.register
def _(expression: OuterRef | ResolvedOuterRef, **kwargs: Any) -> OuterRef | ResolvedOuterRef:
    # An outer reference points to the outer query, which does not change
    # when the expression is moved behind a relation.
    return expression


@extend_expression.register
def _(expression: Q, **kwargs: Any) -> Q:
    field_name: str = kwargs["field_name"]
    expression = deepcopy(expression)

    children = expression.children
    expression.children = []
    for child in children:
        if isinstance(child, tuple):
            key = f"{field_name}{LOOKUP_SEP}{child[0]}"
            value = child[1]

            if value in extend_expression:
                value = extend_expression(child[1], field_name=field_name)

            expression.children.append((key, value))
            continue

        new_expression = extend_expression(child, field_name=field_name)
        expression.children.append(new_expression)  # type: ignore[arg-type]

    return expression


@extend_expression.register
def _(expression: Expression, **kwargs: Any) -> Expression:
    field_name: str = kwargs["field_name"]
    expression = deepcopy(expression)

    # Django keeps a slot for optional expressions, such as an aggregate's filter.
    expressions = [
        extend_expression(expr, field_name=field_name) if expr is not None else None
        for expr in expression.get_source_expressions()
    ]
    expression.set_source_expressions(expressions)  # type: ignore[arg-type]
    return expression


@extend_expression.register
def _(expression: Subquery, **kwargs: Any) -> Subquery:
    field_name: str = kwargs["field_name"]
    expression = deepcopy(expression)

    where_children = expression.query.where.children
    expression.query.where.children = [_extend_subquery(child, field_name=field_name) for child in where_children]

    annotations = expression.query.annotations
    expression.query.annotations = {
        alias: _extend_subquery(annotation, field_name=field_name) for alias, annotation in annotations.items()
    }
    return expression


def _extend_subquery(expression: Any, *, field_name: str) -> Any:
    """For sub-queries, only outer references are rewritten, since they point to the extended query."""
    if expression is None:
        return None

    expression = deepcopy(expression)
    if isinstance(expression, OuterRef | ResolvedOuterRef):
        expression.name = f"{field_name}{LOOKUP_SEP}{expression.name}"
        return expression

    expressions = [_extend_subquery(expr, field_name=field_name) for expr in expression.get_source_expressions()]
    expression.set_source_expressions(expressions)
    return expression
