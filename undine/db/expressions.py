from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.db.models import F, IntegerField, Subquery

from undine.db.meta import get_model_field
from undine.exceptions import ExpressionMultipleOutputFieldError, ExpressionNoOutputFieldError

if TYPE_CHECKING:
    from django.db.models import Field, Model

    from undine.typing import CombinableExpression

__all__ = [
    "SubqueryCount",
    "determine_output_field",
]


class SubqueryCount(Subquery):
    """
    Count to-many related objects using a subquery.
    Should be used instead of "models.Count" when there might be collisions
    between counted related objects and filter conditions.

    >>> class Foo(Model):
    >>>     number = IntegerField()
    >>>
    >>> class Bar(Model):
    >>>     number = IntegerField()
    >>>     example = ForeignKey(Foo, on_delete=CASCADE, related_name="bars")
    >>>
    >>> foo = Foo.objects.create(number=1)
    >>> Bar.objects.create(example=foo, number=2)
    >>> Bar.objects.create(example=foo, number=2)
    >>>
    >>> foo = (
    >>>     Foo.objects.annotate(count=Count("bars"))
    >>>     .filter(bars__number=2)
    >>>     .first()
    >>> )
    >>> assert foo.count == 2

    This fails and asserts that count is 4. The reason is that Bar objects are
    joined twice: once for the count, and once for the filter. Django does not
    reuse the join, since it is not aware that the join is the same.

    Therefore, do this instead:

    >>> foo = (
    >>>     Foo.objects.annotate(
    >>>         count=SubqueryCount(
    >>>             Bar.objects.filter(example=OuterRef("pk")),
    >>>         ),
    >>>     )
    >>>     .filter(bars__number=2)
    >>>     .first()
    >>> )
    """

    template = "(SELECT COUNT(*) FROM (%(subquery)s) _count)"
    output_field = IntegerField()

    def __repr__(self) -> str:
        try:
            subquery = str(self.query)
        except Exception:  # noqa: BLE001
            subquery = "<subquery>"
        return f"<{self.__class__.__name__}{self.template % {'subquery': subquery}}>"


def determine_output_field(expression: CombinableExpression, *, model: type[Model]) -> Field:
    """Determine the `output_field` for the given expression if it doesn't have one."""
    if hasattr(expression, "output_field"):
        return expression.output_field

    possible_output_fields: dict[type[Field], Any] = {}
    for expr in expression.get_source_expressions():
        if hasattr(expr, "output_field"):
            field: Field = expr.output_field
            possible_output_fields[field.__class__] = field.clone()  # type: ignore[attr-defined]
            continue

        if isinstance(expr, F):
            field = get_model_field(model=model, lookup=expr.name)  # type: ignore[assignment]
            possible_output_fields[field.__class__] = field.clone()  # type: ignore[attr-defined]
            continue

    if len(possible_output_fields) == 0:
        raise ExpressionNoOutputFieldError(expr=expression)

    if len(possible_output_fields) > 1:
        raise ExpressionMultipleOutputFieldError(expr=expression, output_fields=list(possible_output_fields))

    return next(iter(possible_output_fields.values()))
