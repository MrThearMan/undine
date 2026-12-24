from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from django.db import router  # noqa: ICN003
from django.db.models import ForeignKey, OneToOneField
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete, pre_save

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator

    from django.db.models import Field, Model


__all__ = [
    "BulkCreateKwargs",
    "get_allowed_bulk_create_fields",
    "get_bulk_create_update_fields",
    "get_save_update_fields",
    "set_forward_ids",
]


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class BulkCreateKwargs(Mapping[str, Any]):
    """Arguments to use in bulk create."""

    update_fields: set[str] | None = dataclasses.field(default=None)

    update_conflicts: bool = dataclasses.field(init=False, default=False)
    unique_fields: set[str] | None = dataclasses.field(init=False, default=None)

    def __post_init__(self) -> None:
        if self.update_fields:
            object.__setattr__(self, "update_conflicts", True)
            object.__setattr__(self, "unique_fields", {"pk"})

    def __iter__(self) -> Iterator[str]:
        return iter(dataclasses.asdict(self))

    def __len__(self) -> int:
        return len(dataclasses.asdict(self))

    def __getitem__(self, key: str) -> Any:
        return dataclasses.asdict(self)[key]

    def __bool__(self) -> bool:
        return self.update_conflicts and bool(self.update_fields) and bool(self.unique_fields)


def get_save_update_fields(instance: Model, *fields: str) -> Iterable[str] | None:
    """
    Update fields to use in saving a model instance.

    >>> instance.save(update_fields=get_save_update_fields(instance, *fields))
    """
    # No need to optimize on create.
    if instance.pk is None:
        return None
    unique_fields: set[str] = set(fields) - {"pk", type(instance)._meta.pk.name}
    # Some fields like 'GenericForeignKey' cannot be in the 'update_fields' set.
    # If they are, we cannot optimize the update to only the fields actually updated.
    if unique_fields.issubset(type(instance)._meta._non_pk_concrete_field_names):  # type: ignore[attr-defined]
        return unique_fields or None
    return None


def get_bulk_create_kwargs(model: type[Model], *fields: str) -> BulkCreateKwargs:
    """
    Get arguments to use in 'queryset.bulk_create' for bulk upsert
    where existing instance is determined by its primary key.

    >>> kwargs = get_bulk_create_kwargs(MyModel, *fields)
    >>> MyModel.objects.bulk_create(objs=instances, **kwargs)
    """
    return BulkCreateKwargs(update_fields=get_bulk_create_update_fields(model, *fields))


def get_bulk_create_update_fields(model: type[Model], *fields: str) -> set[str] | None:
    field_map = get_allowed_bulk_create_fields(model=model)
    allowed_fields = {field for field in fields if field in field_map}
    update_fields = set(fields) & allowed_fields  # Remove unallowed fields.
    return update_fields or None


def get_allowed_bulk_create_fields(model: type[Model]) -> dict[str, Field]:
    return {
        field.name: field  # type: ignore[misc]
        for field in model._meta.get_fields()
        if field.concrete and not field.many_to_many and not getattr(field, "primary_key", False)
    }


def set_forward_ids(instance: Model) -> None:
    """
    Re-set values in related fields for the given instance.

    This prompts their descriptors to update.

    For foreign keys and one-to-one relations, this sets the "_id" value for the field,
    which can be missing if the related instance was set to the field before it was saved.

    For generic foreign keys, this sets the cached content object for the field,
    which would otherwise be missing due to how the GenericForeignKey descriptor works.
    """
    from django.contrib.contenttypes.fields import GenericForeignKey  # noqa: PLC0415

    for field in instance._meta.get_fields():
        if isinstance(field, GenericForeignKey):
            # Note: If the content object was added to the field before it was saved,
            # and is then accessed using the field's descriptor (__get__), this will not work
            # since the content object gets purged from the field cache.
            setattr(instance, field.name, field.get_cached_value(instance, default=None))

        if isinstance(field, ForeignKey | OneToOneField):
            setattr(instance, field.name, getattr(instance, field.name, None))


@contextmanager
def use_save_signals(
    model: type[Model],
    instances: Iterable[Model],
    update_fields: set[str] | None,
) -> Generator[None, None, None]:
    # Saving the instances sets 'adding' to False, so it must be read before the save.
    created = {id(instance): instance._state.adding for instance in instances}  # noqa: SLF001
    # Django's 'Model.save()' sends 'update_fields=None' when it creates an instance.
    signal_update_fields = list(update_fields or [])

    if pre_save.has_listeners(model):
        for instance in instances:
            pre_save.send(
                sender=model,
                instance=instance,
                raw=False,
                using=router.db_for_write(model, instance=instance),
                update_fields=None if created[id(instance)] else signal_update_fields,
            )

    yield

    if post_save.has_listeners(model):
        for instance in instances:
            post_save.send(
                sender=model,
                instance=instance,
                created=created[id(instance)],
                update_fields=None if created[id(instance)] else signal_update_fields,
                raw=False,
                using=router.db_for_write(model, instance=instance),
            )


@contextmanager
def use_delete_signals(
    model: type[Model],
    instances: Iterable[Model],
) -> Generator[None, None, None]:
    if pre_delete.has_listeners(model):
        for instance in instances:
            pre_delete.send(
                sender=model,
                instance=instance,
                using=router.db_for_write(model, instance=instance),
                origin=instance,
            )

    yield

    if post_delete.has_listeners(model):
        for instance in instances:
            post_delete.send(
                sender=model,
                instance=instance,
                using=router.db_for_write(model, instance=instance),
                origin=instance,
            )


@contextmanager
def use_m2m_remove_signals(
    model: type[Model],
    source_to_removed_target_pks: dict[Model, set[Any]],
    *,
    target_name: str,
    reverse: bool,
) -> Generator[None, None, None]:
    if not m2m_changed.has_listeners(model):
        yield
        return

    target_model = getattr(model, target_name).field.remote_field.model

    for source, pk_set in source_to_removed_target_pks.items():
        m2m_changed.send(
            sender=model,
            action="pre_remove",
            instance=source,
            reverse=reverse,
            model=target_model,
            pk_set=pk_set,
            using=router.db_for_write(model, instance=source),
        )

    yield

    for source, pk_set in source_to_removed_target_pks.items():
        m2m_changed.send(
            sender=model,
            action="post_remove",
            instance=source,
            reverse=reverse,
            model=target_model,
            pk_set=pk_set,
            using=router.db_for_write(model, instance=source),
        )


@contextmanager
def use_m2m_add_signals(
    model: type[Model],
    source_to_added_target_pks: dict[Model, set[Any]],
    *,
    target_name: str,
    reverse: bool,
) -> Generator[None, None, None]:
    if not m2m_changed.has_listeners(model):
        yield
        return

    target_model = getattr(model, target_name).field.remote_field.model

    for source, pk_set in source_to_added_target_pks.items():
        m2m_changed.send(
            sender=model,
            action="pre_add",
            instance=source,
            reverse=reverse,
            model=target_model,
            pk_set=pk_set,
            using=router.db_for_write(model, instance=source),
        )

    yield

    for source, pk_set in source_to_added_target_pks.items():
        m2m_changed.send(
            sender=model,
            action="post_add",
            instance=source,
            reverse=reverse,
            model=target_model,
            pk_set=pk_set,
            using=router.db_for_write(model, instance=source),
        )
