from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Exists, F, OuterRef, Q, Value
from django.db.models.functions import Concat

from example_project.app.models import Person, Task

if TYPE_CHECKING:
    from django.db.models import QuerySet


def shared_outer_reference_queryset(*, outer_reference: OuterRef) -> QuerySet[Person]:
    queryset = Person.objects.annotate(
        outer_name=outer_reference,
        joined_name=Concat(F("outer_name"), Value("-"), F("outer_name")),
    )
    filtered_queryset = queryset.filter(Q(name=F("outer_name")) | Q(email=F("outer_name")))
    return filtered_queryset.values("joined_name")


def nested_outer_reference_queryset(*, outer_reference: OuterRef) -> QuerySet[Person]:
    # The nested subquery also references the subquery itself, which must not get the prefix.
    nested_queryset = Task.objects.filter(name=outer_reference, type=OuterRef("email"))
    nested_value = Exists(nested_queryset)
    queryset = Person.objects.filter(nested_value)
    return queryset.values("pk")


def nested_lookup_outer_reference_queryset(*, outer_reference: OuterRef) -> QuerySet[Person]:
    nested_queryset = Task.objects.filter(name=outer_reference)
    nested_values_queryset = nested_queryset.values("pk")
    queryset = Person.objects.filter(tasks__in=nested_values_queryset)
    return queryset.values("pk")
