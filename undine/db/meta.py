from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, TypeGuard

from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.db.models import NOT_PROVIDED, ManyToManyField
from django.db.models.constants import LOOKUP_SEP

from undine.exceptions import ModelFieldDoesNotExistError, ModelFieldNotARelationError
from undine.integrations.modeltranslation import get_translatable_fields, is_translation_field
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import Generator

    from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
    from django.db.models import ForeignKey, ManyToManyRel, Model

    from undine.typing import GenericField, ModelField, RelatedField, ToManyField, ToOneField

__all__ = [
    "generic_foreign_key_for_generic_relation",
    "generic_relations_for_generic_foreign_key",
    "get_many_to_many_through_field",
    "get_model",
    "get_model_field",
    "get_model_fields_for_graphql",
    "get_related_name",
    "is_generic_foreign_key_nullable",
    "is_to_many",
    "is_to_one",
]


def generic_relations_for_generic_foreign_key(fk: GenericForeignKey) -> Generator[GenericRelation, None, None]:
    """Get all GenericRelations for the given GenericForeignKey."""
    from django.contrib.contenttypes.fields import GenericRelation  # noqa: PLC0415

    return (field for field in fk.model._meta._relation_tree if isinstance(field, GenericRelation))


def is_generic_foreign_key_nullable(fk: GenericForeignKey) -> bool:
    """
    Whether the given GenericForeignKey can resolve to None.

    This is the case if either its content type or object id field is nullable,
    since either one being null is enough for `GenericForeignKey.__get__` to return None.
    """
    ct_field = fk.model._meta.get_field(fk.ct_field)
    fk_field = fk.model._meta.get_field(fk.fk_field)
    return ct_field.null or fk_field.null


def generic_foreign_key_for_generic_relation(relation: GenericRelation) -> GenericForeignKey:
    """Get the GenericForeignKey for the given GenericRelation."""
    from django.contrib.contenttypes.fields import GenericForeignKey  # noqa: PLC0415

    return next(
        field
        for field in relation.related_model._meta.get_fields()  # type: ignore[union-attr]
        if (
            isinstance(field, GenericForeignKey)
            and field.fk_field == relation.object_id_field_name
            and field.ct_field == relation.content_type_field_name
        )
    )


def get_model(*, name: str, app_label: str | None = None) -> type[Model] | None:
    """Get model if it exists in the app. Optionally specify 'app_label' to only look in that app."""
    if app_label is not None:
        try:
            return apps.get_model(app_label, name)
        except LookupError:
            return None

    for app_conf in apps.get_app_configs():
        with suppress(LookupError):
            return app_conf.get_model(name)

    return None


def get_model_field(*, model: type[Model], lookup: str) -> ModelField:
    """
    Gets a model field from the given lookup string.

    :param model: Django model to start finding the field from.
    :param lookup: Lookup string using Django's lookup syntax. E.g. "foo__bar__baz".
    """
    parts = lookup.split(LOOKUP_SEP)
    last = len(parts)
    field: ModelField | None = None

    for part_num, part in enumerate(parts, start=1):
        if part == "pk":
            field = model._meta.pk
        else:
            try:
                field = model._meta.get_field(part)  # type: ignore[assignment]
            except FieldDoesNotExist as error:
                if not part.endswith("_set"):
                    raise ModelFieldDoesNotExistError(field=part, model=model) from error

                # Field might be a reverse many-related field without `related_name`, in which case
                # the `model._meta.fields_map` will store the relation without the "_set" suffix.
                try:
                    field = model._meta.get_field(part.removesuffix("_set"))  # type: ignore[assignment]
                except FieldDoesNotExist as error:
                    raise ModelFieldDoesNotExistError(field=part, model=model) from error

        if part_num == last:
            break

        if not field.is_relation:  # type: ignore[union-attr]
            raise ModelFieldNotARelationError(field=part, model=model)

        model = field.related_model  # type: ignore[union-attr,assignment]

    if field is None:  # pragma: no cover
        raise ModelFieldDoesNotExistError(field=lookup, model=model) from None

    return field


def get_many_to_many_through_field(field: ManyToManyField | ManyToManyRel) -> ForeignKey:
    """
    Get the field on the through model corresponding to the given many to many field.

    Here is a diagram that represents a many-to-many relationship from 'model_1' to 'model_2',
    where 'model_1' has the 'ManyToManyField' to 'model_2'.

    ( model_1 ).<m2m_field> <-- <source>.( through_model ).<target> --> <m2m_rel>.( model_2 )

    For 'model_1.m2m_field', this function returns 'through_model.source'.
    For 'model_2.m2m_rel', this function returns 'through_model.target'.
    """
    if isinstance(field, ManyToManyField):
        return field.remote_field.through._meta.get_field(field.m2m_reverse_field_name())  # type: ignore[union-attr,return-value]
    return field.through._meta.get_field(field.field.m2m_field_name())  # type: ignore[union-attr,return-value]


def get_related_name(related_field: RelatedField | GenericField) -> str:  # pragma: no cover
    """
    Name by which the relation of this field can be used in:

    - Accessing the relation from a model instance: `instance.related_name.all()`
    - Pre-fetching: `qs.select_related("related_name")` or `qs.prefetch_related("related_name")`
    """
    if hasattr(related_field, "accessor_name"):
        return related_field.accessor_name or related_field.name
    if hasattr(related_field, "get_accessor_name"):  # Django < 5.1
        return related_field.get_accessor_name() or related_field.name
    return related_field.name


def get_related_query_name(related_field: RelatedField | GenericField) -> str:
    """
    Name by which the relation of this field can be used in:

    - Query expressions: `qs.filter(query_name__exact=...)`
    """
    if hasattr(related_field, "related_query_name"):
        if callable(related_field.related_query_name):
            return related_field.related_query_name() or related_field.name
        return related_field.related_query_name or related_field.name
    return related_field.name


def get_field_name(related_field: RelatedField | GenericField) -> str:
    """
    Name by which the relation of this field can be used in:

    - Model meta options: `Model._meta.get_fields("query_name")`
    """
    return related_field.name


def get_model_fields_for_graphql(
    model: type[Model],
    *,
    exclude_nonsaveable: bool = False,
) -> Generator[ModelField, None, None]:
    """
    Get all fields from the model that should be included in a GraphQL schema.

    :param model: The model to get fields from.
    :param exclude_nonsaveable: Whether to include non-relational fields that are not editable or not concrete.
    """
    translatable_fields = get_translatable_fields(model)

    include_translatable = undine_settings.MODELTRANSLATION_INCLUDE_TRANSLATABLE
    """Whether to include translatable fields."""

    include_translations = undine_settings.MODELTRANSLATION_INCLUDE_TRANSLATIONS
    """Whether to include translation fields."""

    for model_field in model._meta._get_fields():
        is_relation = bool(getattr(model_field, "is_relation", False))  # Does field reference a relation?
        editable = bool(getattr(model_field, "editable", True))  # Is field value editable by users?
        concrete = bool(getattr(model_field, "concrete", True))  # Does field correspond to a db column?

        if is_relation:
            yield model_field  # type: ignore[misc]
            continue

        if exclude_nonsaveable and (not editable or not concrete):
            continue

        if not include_translatable and model_field.name in translatable_fields:
            continue

        if not include_translations and is_translation_field(model_field):  # type: ignore[arg-type]
            continue

        yield model_field  # type: ignore[misc]


def is_to_one(field: ModelField | GenericField) -> TypeGuard[ToOneField]:
    is_one_to_one = bool(getattr(field, "one_to_one", False))
    is_many_to_one = bool(getattr(field, "many_to_one", False))
    return is_one_to_one or is_many_to_one


def is_to_many(field: ModelField | GenericField) -> TypeGuard[ToManyField]:
    is_one_to_many = bool(getattr(field, "one_to_many", False))
    is_many_to_many = bool(getattr(field, "many_to_many", False))
    return is_one_to_many or is_many_to_many


def is_generic_foreign_key(field: ModelField | GenericField) -> TypeGuard[GenericForeignKey]:
    is_many_to_one = bool(getattr(field, "many_to_one", False))
    has_content_type_field = hasattr(field, "ct_field")
    has_object_id_field = hasattr(field, "fk_field")
    return is_many_to_one and has_content_type_field and has_object_id_field


def has_default(field: ModelField | GenericField) -> bool:
    has_auto_default = bool(getattr(field, "auto_now", False)) or bool(getattr(field, "auto_now_add", False))
    return has_auto_default or getattr(field, "default", NOT_PROVIDED) is not NOT_PROVIDED
