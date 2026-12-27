from __future__ import annotations

from types import FunctionType
from typing import Any

from django.contrib.contenttypes.fields import GenericForeignKey
from django.db.models import F, Model, Q, QuerySet
from graphql import GraphQLList, GraphQLNonNull, GraphQLType

from undine.converters import is_many
from undine.converters.refs import LazyLambda, TypeRef
from undine.core.reflection import get_non_null_type, get_origin_or_noop, is_namedtuple
from undine.db.meta import get_model_field
from undine.exceptions import ModelFieldDoesNotExistError, ModelFieldNotARelationOfModelError
from undine.federation import FederationType
from undine.mutation.mutation_type import MutationType
from undine.parsers.parse_annotations import parse_return_annotation
from undine.query.calculation import Calculation
from undine.query.interface_type import InterfaceField, InterfaceType
from undine.query.pagination import OffsetPagination
from undine.query.query_type import LazyGenericForeignKey, LazyRelation, QueryType
from undine.query.union_type import UnionType
from undine.relay import Connection
from undine.typing import CombinableExpression, ModelField


@is_many.register
def _(ref: ModelField, **kwargs: Any) -> bool:
    return bool(ref.many_to_many) or bool(ref.one_to_many)


@is_many.register
def _(ref: type[Model], **kwargs: Any) -> bool:
    try:
        field = get_model_field(model=kwargs["model"], lookup=kwargs["name"])
    except ModelFieldDoesNotExistError:
        return False

    if field.related_model != ref:
        raise ModelFieldNotARelationOfModelError(field=field.name, model=kwargs["model"], related=ref)

    return is_many(field, **kwargs)


@is_many.register
def _(ref: TypeRef, **kwargs: Any) -> bool:
    ann = get_non_null_type(ref.value)  # type: ignore[arg-type]
    annotation = get_origin_or_noop(ann)
    return (
        isinstance(annotation, type)
        and issubclass(annotation, list | set | tuple | QuerySet)
        and not is_namedtuple(annotation)
    )


@is_many.register
def _(ref: CombinableExpression, **kwargs: Any) -> bool:
    return is_many(ref.output_field, **kwargs)


@is_many.register
def _(_: F | Q, **kwargs: Any) -> bool:
    return False


@is_many.register
def _(ref: LazyRelation, **kwargs: Any) -> bool:
    return is_many(ref.field, **kwargs)


@is_many.register
def _(_: LazyGenericForeignKey, **kwargs: Any) -> bool:
    return False


@is_many.register
def _(_: LazyLambda, **kwargs: Any) -> bool:
    return False


@is_many.register
def _(ref: type[Calculation], **kwargs: Any) -> bool:
    return is_many(TypeRef(value=ref.__returns__), **kwargs)


@is_many.register
def _(ref: GraphQLType, **kwargs: Any) -> bool:
    return isinstance(ref, GraphQLList) or (isinstance(ref, GraphQLNonNull) and isinstance(ref.of_type, GraphQLList))


@is_many.register
def _(ref: FunctionType, **kwargs: Any) -> bool:
    ann = get_non_null_type(parse_return_annotation(ref))
    annotation = get_origin_or_noop(ann)
    return (
        isinstance(annotation, type)
        and issubclass(annotation, list | set | tuple | QuerySet)
        and not is_namedtuple(annotation)
    )


@is_many.register
def _(_: type[QueryType], **kwargs: Any) -> bool:
    field = get_model_field(model=kwargs["model"], lookup=kwargs["name"])
    return is_many(field, **kwargs)


@is_many.register
def _(_: type[MutationType], **kwargs: Any) -> bool:
    field = get_model_field(model=kwargs["model"], lookup=kwargs["name"])
    return is_many(field, **kwargs)


@is_many.register
def _(_: type[InterfaceType], **kwargs: Any) -> bool:
    return False


@is_many.register
def _(_: type[FederationType], **kwargs: Any) -> bool:
    return False


@is_many.register  # Required for Django<5.1
def _(_: GenericForeignKey, **kwargs: Any) -> bool:
    return False


@is_many.register
def _(_: Connection, **kwargs: Any) -> bool:
    # Connection edges have many nodes, but the connection itself is a single node.
    return False


@is_many.register
def _(_: OffsetPagination, **kwargs: Any) -> bool:
    return True


@is_many.register
def _(_: type[UnionType], **kwargs: Any) -> bool:
    # You always want multiple results from a union,
    # otherwise you should know its type beforehand.
    return True


@is_many.register
def _(_: InterfaceField, **kwargs: Any) -> bool:
    field = get_model_field(model=kwargs["model"], lookup=kwargs["name"])
    return is_many(field, **kwargs)
