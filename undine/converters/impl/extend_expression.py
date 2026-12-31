from __future__ import annotations

from copy import copy, deepcopy
from typing import Any

from django.db.models import Expression, F, OuterRef, Q, Subquery
from django.db.models.constants import LOOKUP_SEP
from django.db.models.expressions import ResolvedOuterRef
from django.db.models.sql import Query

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
        extend_expression(source_expression, field_name=field_name) if source_expression is not None else None
        for source_expression in expression.get_source_expressions()
    ]
    expression.set_source_expressions(expressions)  # type: ignore[arg-type]
    return expression


@extend_expression.register
def _(expression: Subquery, **kwargs: Any) -> Subquery:
    field_name: str = kwargs["field_name"]
    return _prefix_outer_references(expression, field_name=field_name)


def _prefix_outer_references(expression: Any, *, field_name: str) -> Any:
    # Django resolves the outer references that point to a query inside the subquery to columns.
    # So a resolved outer reference that is left, at any depth, points to the extended query,
    # and an unresolved one points past it.
    # Nodes are copied and never changed in place: a copied query shares them with the original,
    # and Django reuses one annotation object in every place that references it.
    if expression is None or isinstance(expression, OuterRef):
        return expression

    # A lookup such as "field__in=queryset" keeps the nested query without a Subquery around it.
    if isinstance(expression, Query):
        return _prefix_query_outer_references(expression, field_name=field_name)

    expression = copy(expression)
    if isinstance(expression, ResolvedOuterRef):
        expression.name = f"{field_name}{LOOKUP_SEP}{expression.name}"
        return expression

    if isinstance(expression, Subquery):
        expression.query = _prefix_query_outer_references(expression.query, field_name=field_name)
        return expression

    source_expressions = [
        _prefix_outer_references(source_expression, field_name=field_name)
        for source_expression in expression.get_source_expressions()
    ]
    expression.set_source_expressions(source_expressions)
    return expression


def _prefix_query_outer_references(query: Query, *, field_name: str) -> Query:
    query = query.clone()
    query.where.children = [_prefix_outer_references(child, field_name=field_name) for child in query.where.children]
    query.annotations = {
        alias: _prefix_outer_references(annotation, field_name=field_name)
        for alias, annotation in query.annotations.items()
    }
    return query
