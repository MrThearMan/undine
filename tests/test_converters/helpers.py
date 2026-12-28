from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import F, Q, Value
from django.db.models.functions import Concat

from example_project.app.models import Person

if TYPE_CHECKING:
    from django.db.models import OuterRef, QuerySet


def shared_outer_reference_queryset(*, outer_reference: OuterRef) -> QuerySet[Person]:
    """Queryset where one outer reference annotation is used twice in a filter and in an annotation."""
    queryset = Person.objects.annotate(
        outer_name=outer_reference,
        joined_name=Concat(F("outer_name"), Value("-"), F("outer_name")),
    )
    filtered_queryset = queryset.filter(Q(name=F("outer_name")) | Q(email=F("outer_name")))
    return filtered_queryset.values("joined_name")
