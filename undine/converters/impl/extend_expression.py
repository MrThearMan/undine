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
    return deepcopy(expression)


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

    # Copying the subquery does not copy the expressions in the query's annotations,
    # so each expression is copied once here before its outer references are rewritten.
    where_children = (deepcopy(child) for child in expression.query.where.children)
    expression.query.where.children = [
        _extend_outer_references(child, field_name=field_name) for child in where_children
    ]

    annotations = {alias: deepcopy(annotation) for alias, annotation in expression.query.annotations.items()}
    expression.query.annotations = {
        alias: _extend_outer_references(annotation, field_name=field_name) for alias, annotation in annotations.items()
    }
    return expression


def _extend_outer_references(expression: Any, *, field_name: str) -> Any:
    # Outer references in a subquery point to the extended query, so only they get the prefix.
    if expression is None:
        return None

    if isinstance(expression, OuterRef | ResolvedOuterRef):
        expression.name = f"{field_name}{LOOKUP_SEP}{expression.name}"
        return expression

    source_expressions = [
        _extend_outer_references(source_expression, field_name=field_name)
        for source_expression in expression.get_source_expressions()
    ]
    expression.set_source_expressions(source_expressions)
    return expression
