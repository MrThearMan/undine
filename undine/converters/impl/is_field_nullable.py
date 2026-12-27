from __future__ import annotations

from types import FunctionType, NoneType, UnionType
from typing import Any, get_origin

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.db.models import F, Field, ManyToManyRel, ManyToOneRel, OneToOneRel, Q
from graphql import GraphQLNonNull, GraphQLType

from undine.converters import is_field_nullable
from undine.converters.refs import LazyLambda, TypeRef
from undine.core.reflection import get_flattened_generic_params
from undine.db.meta import get_model_field, is_generic_foreign_key_nullable
from undine.federation import FederationType
from undine.parsers.parse_annotations import parse_return_annotation
from undine.query.calculation import Calculation
from undine.query.interface_type import InterfaceField
from undine.query.pagination import OffsetPagination
from undine.query.query_type import Field as UndineField
from undine.query.query_type import LazyGenericForeignKey, LazyRelation, QueryType
from undine.relay import Connection
from undine.typing import CombinableExpression


@is_field_nullable.register
def _(ref: Field, **kwargs: Any) -> bool:
    return getattr(ref, "null", False)


@is_field_nullable.register
def _(_: OneToOneRel, **kwargs: Any) -> bool:
    return True


@is_field_nullable.register
def _(_: ManyToOneRel | ManyToManyRel, **kwargs: Any) -> bool:
    return False


@is_field_nullable.register
def _(ref: CombinableExpression, **kwargs: Any) -> bool:
    return is_field_nullable(ref.output_field, **kwargs)


@is_field_nullable.register
def _(_: F, **kwargs: Any) -> bool:
    caller: UndineField = kwargs["caller"]
    field = get_model_field(model=caller.query_type.__model__, lookup=caller.field_name)
    return is_field_nullable(field, **kwargs)


@is_field_nullable.register
def _(_: Q, **kwargs: Any) -> bool:
    return False


@is_field_nullable.register
def _(ref: LazyRelation, **kwargs: Any) -> bool:
    return is_field_nullable(ref.field, **kwargs)


@is_field_nullable.register
def _(ref: LazyGenericForeignKey, **kwargs: Any) -> bool:
    return is_generic_foreign_key_nullable(ref.field)


@is_field_nullable.register
def _(_: LazyLambda, **kwargs: Any) -> bool:
    return False


@is_field_nullable.register
def _(ref: TypeRef, **kwargs: Any) -> bool:
    origin = get_origin(ref.value)
    if origin is not UnionType:
        return False
    return NoneType in get_flattened_generic_params(ref.value)


@is_field_nullable.register
def _(ref: type[Calculation], **kwargs: Any) -> bool:
    return is_field_nullable(TypeRef(value=ref.__returns__))


@is_field_nullable.register
def _(ref: GraphQLType, **kwargs: Any) -> bool:
    return not isinstance(ref, GraphQLNonNull)


@is_field_nullable.register
def _(ref: FunctionType, **kwargs: Any) -> bool:
    annotation = parse_return_annotation(ref)
    if not isinstance(annotation, UnionType):
        return False
    return NoneType in get_flattened_generic_params(annotation)


@is_field_nullable.register
def _(_: type[QueryType], **kwargs: Any) -> bool:
    caller: UndineField = kwargs["caller"]
    field = get_model_field(model=caller.query_type.__model__, lookup=caller.field_name)
    return is_field_nullable(field, **kwargs)


@is_field_nullable.register
def _(_: type[FederationType], **kwargs: Any) -> bool:
    return False


@is_field_nullable.register  # Required for Django<5.1
def _(ref: GenericForeignKey, **kwargs: Any) -> bool:
    return is_generic_foreign_key_nullable(ref)


@is_field_nullable.register
def _(_: GenericRelation, **kwargs: Any) -> bool:
    # Reverse relations are always nullable (Django can't enforce that a
    # foreign key on the related model points to this model).
    return True


@is_field_nullable.register
def _(_: Connection, **kwargs: Any) -> bool:
    return False


@is_field_nullable.register
def _(_: OffsetPagination, **kwargs: Any) -> bool:
    return False


@is_field_nullable.register
def _(_: InterfaceField, **kwargs: Any) -> bool:
    caller: UndineField = kwargs["caller"]
    field = get_model_field(model=caller.query_type.__model__, lookup=caller.field_name)
    return is_field_nullable(field, **kwargs)
