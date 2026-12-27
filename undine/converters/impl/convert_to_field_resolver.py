from __future__ import annotations

from contextlib import suppress
from types import FunctionType
from typing import Any, Never

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.db.models import F, Q
from graphql import GraphQLFieldResolver, GraphQLID, GraphQLType, GraphQLWrappingType

from undine.converters import convert_to_field_resolver
from undine.converters.refs import LazyLambda, TypeRef
from undine.db.meta import get_model_field
from undine.exceptions import FunctionDispatcherError, MissingFederationReferenceResolverError, RegistryMissingTypeError
from undine.federation import FederationType
from undine.query.calculation import Calculation
from undine.query.interface_type import InterfaceField
from undine.query.pagination import OffsetPagination
from undine.query.query_type import Field, LazyGenericForeignKey, LazyRelation, QueryType
from undine.relay import Connection, Node
from undine.resolvers.query.model_field import (
    ModelAttributeResolver,
    ModelGenericForeignKeyResolver,
    ModelManyRelatedFieldResolver,
    ModelSingleRelatedFieldResolver,
)
from undine.resolvers.query.query_type import NestedQueryTypeManyResolver, NestedQueryTypeSingleResolver
from undine.resolvers.query.relay import GlobalIDResolver, NestedConnectionResolver
from undine.resolvers.query.simple import FieldFunctionResolver
from undine.typing import CombinableExpression, ModelField, ToManyField, ToOneField


@convert_to_field_resolver.register
def _(ref: FunctionType, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return FieldFunctionResolver(func=ref, field=caller)


@convert_to_field_resolver.register
def _(_: ModelField, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelAttributeResolver(field=caller)


@convert_to_field_resolver.register
def _(_: ToOneField, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelSingleRelatedFieldResolver(field=caller)


@convert_to_field_resolver.register
def _(_: ToManyField, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelManyRelatedFieldResolver(field=caller)


@convert_to_field_resolver.register
def _(_: CombinableExpression | F | Q, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelAttributeResolver(field=caller)


@convert_to_field_resolver.register
def _(ref: LazyRelation, **kwargs: Any) -> GraphQLFieldResolver:
    try:
        value = ref.get_type()
    except RegistryMissingTypeError:
        value = ref.field  # type: ignore[assignment]

    return convert_to_field_resolver(value, **kwargs)


@convert_to_field_resolver.register
def _(ref: LazyGenericForeignKey, **kwargs: Any) -> GraphQLFieldResolver:
    return convert_to_field_resolver(ref.field, **kwargs)


@convert_to_field_resolver.register
def _(ref: LazyLambda, **kwargs: Any) -> GraphQLFieldResolver:
    return convert_to_field_resolver(ref.callback(), **kwargs)


@convert_to_field_resolver.register
def _(_: type[Calculation], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelAttributeResolver(field=caller, static=False)


@convert_to_field_resolver.register
def _(ref: TypeRef, **kwargs: Any) -> Never:
    caller: Field = kwargs["caller"]
    msg = f"Must define a custom resolve for '{caller.name}' since using python type '{ref.value}' as a reference."
    raise FunctionDispatcherError(msg)


@convert_to_field_resolver.register
def _(ref: GraphQLType, **kwargs: Any) -> Never:
    caller: Field = kwargs["caller"]
    msg = f"Must define a custom resolve for '{caller.name}' since using GraphQLType '{ref}' as a reference."
    raise FunctionDispatcherError(msg)


@convert_to_field_resolver.register
def _(ref: GraphQLWrappingType, **kwargs: Any) -> GraphQLFieldResolver:
    return convert_to_field_resolver(ref.of_type, **kwargs)


@convert_to_field_resolver.register
def _(_: GraphQLID, **kwargs: Any) -> GraphQLFieldResolver:  # type: ignore[valid-type]
    caller: Field = kwargs["caller"]
    if Node in caller.query_type.__interfaces__:
        return GlobalIDResolver(typename=caller.query_type.__schema_name__)
    return ModelAttributeResolver(field=caller)


@convert_to_field_resolver.register
def _(_: GenericForeignKey, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelGenericForeignKeyResolver(field=caller)


@convert_to_field_resolver.register
def _(_: GenericRelation, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return ModelManyRelatedFieldResolver(field=caller)


@convert_to_field_resolver.register
def _(ref: type[QueryType], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    if caller.many:
        return NestedQueryTypeManyResolver(field=caller, query_type=ref)
    return NestedQueryTypeSingleResolver(field=caller, query_type=ref)


@convert_to_field_resolver.register
def _(ref: type[FederationType], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    raise MissingFederationReferenceResolverError(cls=caller.query_type, name=caller.name, ref=ref)


@convert_to_field_resolver.register
def _(ref: Connection, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return NestedConnectionResolver(connection=ref, field=caller)


@convert_to_field_resolver.register
def _(ref: OffsetPagination, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Field = kwargs["caller"]
    return NestedQueryTypeManyResolver(query_type=ref.query_type, field=caller)  # type: ignore[arg-type]


@convert_to_field_resolver.register
def _(ref: InterfaceField, **kwargs: Any) -> GraphQLFieldResolver:
    with suppress(FunctionDispatcherError):
        return convert_to_field_resolver(ref.ref, **kwargs)

    caller: Field = kwargs["caller"]
    field = get_model_field(model=caller.query_type.__model__, lookup=caller.field_name)
    return convert_to_field_resolver(field, **kwargs)
