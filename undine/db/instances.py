from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from undine.exceptions import (
    GraphQLDuplicatePrimaryKeysError,
    GraphQLModelFieldNotFoundError,
    GraphQLModelNotFoundError,
    GraphQLModelsNotFoundError,
    GraphQLMultipleModelsFoundError,
    GraphQLPrimaryKeysMissingError,
)

if TYPE_CHECKING:
    from django.db.models import Manager, Model, QuerySet


__all__ = [
    "get_instance_by_field_or_raise",
    "get_instance_by_field_or_raise_async",
    "get_instance_or_raise",
    "get_instance_or_raise_async",
    "get_instances_or_raise",
    "get_pks_from_list_of_dicts",
]


def get_default_manager[T: Model](model: type[T]) -> Manager[T]:
    """Get the default manager for the given model."""
    return model._meta.default_manager  # type: ignore[return-value]


def get_instance_or_raise[T: Model](*, model: type[T], pk: Any) -> T:
    """
    Get model instance by the given key with the given primary key.

    :raises GraphQLModelNotFoundError: If an instance for the given primary key does not exist.
    """
    try:
        return get_default_manager(model).get(pk=pk)
    except model.DoesNotExist as error:  # type: ignore[attr-defined]
        raise GraphQLModelNotFoundError(pk=pk, model=model) from error


async def get_instance_or_raise_async[T: Model](*, model: type[T], pk: Any) -> T:
    """
    Get model instance by the given key with the given primary key.

    :raises GraphQLModelNotFoundError: If an instance for the given primary key does not exist.
    """
    try:
        return await get_default_manager(model).aget(pk=pk)
    except model.DoesNotExist as error:  # type: ignore[attr-defined]
        raise GraphQLModelNotFoundError(pk=pk, model=model) from error


def get_instances_or_raise[T: Model](*, model: type[T], pks: list[Any]) -> list[T]:
    """
    Get model instances by the given primary keys.

    :raises GraphQLModelsNotFoundError: If an instance for any of the given primary keys does not exist.
    """
    instances: list[T] = list(get_default_manager(model).filter(pk__in=pks))
    missing = set(pks) - {instance.pk for instance in instances}
    if missing:
        if len(missing) == 1:
            raise GraphQLModelNotFoundError(pk=missing.pop(), model=model)
        raise GraphQLModelsNotFoundError(missing=missing, model=model)
    return instances


def get_instance_by_field_or_raise(*, queryset: QuerySet, field_name: str, value: Any) -> Model:
    """
    Get model instances by the given field and value.

    :raises GraphQLModelFieldNotFoundError: If an instance for the given field and value does not exist.
    :raises GraphQLMultipleModelsFoundError: If the database matches multiple instances for the given field and value.
    """
    try:
        return queryset.get(**{field_name: value})
    except queryset.model.DoesNotExist as error:  # type: ignore[attr-defined]
        raise GraphQLModelFieldNotFoundError(field=field_name, value=value, model=queryset.model) from error
    except queryset.model.MultipleObjectsReturned as error:  # type: ignore[attr-defined]
        raise GraphQLMultipleModelsFoundError(field=field_name, value=value, model=queryset.model) from error


async def get_instance_by_field_or_raise_async(*, queryset: QuerySet, field_name: str, value: Any) -> Model:
    """
    Get model instances by the given field and value.

    :raises GraphQLModelFieldNotFoundError: If an instance for the given field and value does not exist.
    :raises GraphQLMultipleModelsFoundError: If an instance for the given field and value matches multiple instances.
    """
    try:
        return await queryset.aget(**{field_name: value})
    except queryset.model.DoesNotExist as error:  # type: ignore[attr-defined]
        raise GraphQLModelFieldNotFoundError(field=field_name, value=value, model=queryset.model) from error
    except queryset.model.MultipleObjectsReturned as error:  # type: ignore[attr-defined]
        raise GraphQLMultipleModelsFoundError(field=field_name, value=value, model=queryset.model) from error


def get_pks_from_list_of_dicts(input_data: list[dict[str, Any]]) -> list[Any]:
    """
    Gets primary keys from a list of dicts while validating that each item in list has a pk
    and there are no duplicates. Primary keys are in the same order as in the given list.

    :raises GraphQLPrimaryKeysMissingError: Some items don't have pk.
    :raises GraphQLDuplicatePrimaryKeysError: There are some duplicate primary keys.
    """
    pks = [data["pk"] for data in input_data if "pk" in data]
    if len(pks) != len(input_data):
        raise GraphQLPrimaryKeysMissingError(got=len(pks), expected=len(input_data))

    if len(set(pks)) != len(pks):
        duplicates = [item for item, count in Counter(pks).items() if count > 1]
        raise GraphQLDuplicatePrimaryKeysError(duplicates=duplicates)

    return pks
