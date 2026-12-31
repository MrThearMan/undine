from __future__ import annotations

import asyncio
import datetime as dt
import types
import uuid
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator
from contextlib import suppress
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum
from importlib import import_module
from types import FunctionType
from typing import Any, get_origin, is_typeddict

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRel, GenericRelation
from django.db.models import (
    BigIntegerField,
    BinaryField,
    BooleanField,
    CharField,
    DateField,
    DateTimeField,
    DecimalField,
    DurationField,
    EmailField,
    F,
    FileField,
    FloatField,
    ForeignKey,
    GeneratedField,
    GenericIPAddressField,
    ImageField,
    IntegerChoices,
    IntegerField,
    IPAddressField,
    JSONField,
    ManyToManyField,
    ManyToManyRel,
    ManyToOneRel,
    Model,
    OneToOneField,
    OneToOneRel,
    Q,
    TextChoices,
    TextField,
    TimeField,
    URLField,
    UUIDField,
)
from django.db.models.fields.related_descriptors import (
    ForwardManyToOneDescriptor,
    ManyToManyDescriptor,
    ReverseManyToOneDescriptor,
    ReverseOneToOneDescriptor,
)
from django.db.models.query_utils import DeferredAttribute
from django.utils.encoding import force_str
from graphql import (
    GraphQLBoolean,
    GraphQLEnumType,
    GraphQLEnumValue,
    GraphQLError,
    GraphQLField,
    GraphQLFloat,
    GraphQLID,
    GraphQLInputField,
    GraphQLInputObjectType,
    GraphQLInputType,
    GraphQLInt,
    GraphQLInterfaceType,
    GraphQLList,
    GraphQLNonNull,
    GraphQLObjectType,
    GraphQLOutputType,
    GraphQLScalarType,
    GraphQLString,
    GraphQLUnionType,
    Undefined,
    assert_enum_value_name,
)

from undine.converters import convert_lookup_to_graphql_type, convert_to_description, convert_to_graphql_type
from undine.converters.refs import LazyLambda, MaybeManyOrNonNull, TypeRef
from undine.core.reflection import (
    FunctionEqualityWrapper,
    get_flattened_generic_params,
    is_annotated,
    is_namedtuple,
    is_union_origin,
)
from undine.core.text import to_camel_case, to_pascal_case, to_schema_name
from undine.db.meta import generic_relations_for_generic_foreign_key, get_model_field
from undine.db.model_fields import TextChoicesField
from undine.exceptions import (
    FunctionDispatcherError,
    GraphQLChoicesEnumNameCollisionError,
    GraphQLDuplicateTypeError,
    GraphQLTypedDictAnnotatedIncorrectMetadataError,
    InvalidGraphQLEnumChoiceKeyError,
    RegistryMissingTypeError,
)
from undine.federation import FederationType
from undine.federation.entities import EntitiesRef
from undine.filtering import LookupRef, UnionFilterRef
from undine.gql.type_registry import (
    GRAPHQL_REGISTRY,
    get_or_create_graphql_enum,
    get_or_create_graphql_input_object_type,
    get_or_create_graphql_object_type,
)
from undine.gql.types import non_null
from undine.mutation.mutation_type import Input, MutationType, MutationTypeMeta
from undine.parsers.parse_annotations import parse_first_param_type, parse_return_annotation
from undine.parsers.parse_nullability import parse_is_nullable
from undine.query.calculation import Calculation
from undine.query.interface_type import InterfaceField, InterfaceType
from undine.query.pagination import OffsetPagination
from undine.query.query_type import Field, LazyGenericForeignKey, LazyRelation, QueryType
from undine.query.union_type import UnionType
from undine.relay import Connection, PageInfoType
from undine.resolvers.query.simple import NamedTupleFieldResolver, TypedDictFieldResolver
from undine.scalars import (
    GraphQLAny,
    GraphQLBase64,
    GraphQLBigInt,
    GraphQLDate,
    GraphQLDateTime,
    GraphQLDecimal,
    GraphQLDuration,
    GraphQLEmail,
    GraphQLFile,
    GraphQLImage,
    GraphQLIP,
    GraphQLIPv4,
    GraphQLIPv6,
    GraphQLJSON,
    GraphQLTime,
    GraphQLURL,
    GraphQLUUID,
)
from undine.settings import undine_settings
from undine.subscription.signals import QueryTypeSignalSubscription
from undine.typing import ID, CombinableExpression, ModelField, eval_type

# --- Python types -------------------------------------------------------------------------------------------------


@convert_to_graphql_type.register
def _(ref: str, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    model_field = get_model_field(model=kwargs["model"], lookup=ref)
    return convert_to_graphql_type(model_field, **kwargs)


@convert_to_graphql_type.register
def _(_: type[str], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLString


@convert_to_graphql_type.register
def _(_: type[bool], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLBoolean


@convert_to_graphql_type.register
def _(_: type[int], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLInt


@convert_to_graphql_type.register
def _(_: type[float], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLFloat


@convert_to_graphql_type.register
def _(_: type[Decimal], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDecimal


@convert_to_graphql_type.register
def _(_: type[dt.datetime], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDateTime


@convert_to_graphql_type.register
def _(_: type[dt.date], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDate


@convert_to_graphql_type.register
def _(_: type[dt.time], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLTime


@convert_to_graphql_type.register
def _(_: type[dt.timedelta], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDuration


@convert_to_graphql_type.register
def _(_: type[uuid.UUID], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLUUID


@convert_to_graphql_type.register
def _(ref: type[Enum], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.__module__}.{ref.__qualname__}"
    values: dict[str, GraphQLEnumValue] = {}
    member: Enum
    for member in ref.__members__.values():
        key = str(member.name)
        value = str(member.value)
        values[key] = GraphQLEnumValue(value=member, description=value if value != key else None)

    return _get_or_create_choices_enum(
        name=ref.__name__,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(ref: type[StrEnum], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.__module__}.{ref.__qualname__}"
    values: dict[str, GraphQLEnumValue] = {}
    member: StrEnum
    for member in ref.__members__.values():
        key = str(member.value)
        values[key] = GraphQLEnumValue(value=member, description=member.name if member.name != key else None)

    return _get_or_create_choices_enum(
        name=ref.__name__,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(ref: type[IntEnum], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.__module__}.{ref.__qualname__}"
    values: dict[str, GraphQLEnumValue] = {}
    member: IntEnum
    for member in ref.__members__.values():
        key = str(member.name)
        value = str(member.value)
        values[key] = GraphQLEnumValue(value=member, description=f"Value: {value}")

    return _get_or_create_choices_enum(
        name=ref.__name__,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(ref: type[TextChoices], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.__module__}.{ref.__qualname__}"
    values: dict[str, GraphQLEnumValue] = {}
    member: TextChoices
    for member in ref.__members__.values():
        key = str(member.value)
        values[key] = GraphQLEnumValue(value=member, description=force_str(member.label))

    return _get_or_create_choices_enum(
        name=ref.__name__,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(ref: type[IntegerChoices], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.__module__}.{ref.__qualname__}"
    values: dict[str, GraphQLEnumValue] = {}
    member: IntegerChoices
    for member in ref.__members__.values():
        key = str(member.name)
        values[key] = GraphQLEnumValue(value=member, description=force_str(member.label))

    return _get_or_create_choices_enum(
        name=ref.__name__,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(_: ID, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLID


@convert_to_graphql_type.register
def _(_: type, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLAny


@convert_to_graphql_type.register
def _(ref: type[list], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    args = get_flattened_generic_params(ref)

    nullable = types.NoneType in args
    if nullable:
        args = tuple(arg for arg in args if arg is not types.NoneType)

    # For lists without type, or with a union type, default to any.
    if len(args) != 1:
        return GraphQLList(GraphQLAny)

    graphql_type = convert_to_graphql_type(args[0], **kwargs)
    if not nullable:
        graphql_type = non_null(graphql_type)

    return GraphQLList(graphql_type)


@convert_to_graphql_type.register
def _(ref: type[dict], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not is_typeddict(ref):
        return GraphQLJSON

    module_globals = vars(import_module(ref.__module__))
    is_input = kwargs.get("is_input", False)
    total: bool = getattr(ref, "__total__", True)

    description = convert_to_description(ref)

    if is_input:
        input_fields: dict[str, GraphQLInputField] = {}
        for key, value in ref.__annotations__.items():
            evaluated_type = eval_type(value, globals_=module_globals)

            if is_annotated(evaluated_type):
                input_ = evaluated_type.__metadata__[0]  # type: ignore[attr-defined]
                if isinstance(input_, str):
                    input_ = Input(description=input_)

                if not isinstance(input_, Input):
                    raise GraphQLTypedDictAnnotatedIncorrectMetadataError(typed_dict=ref, field=key, expected=Input)

                input_.ref = evaluated_type.__args__[0]  # type: ignore[attr-defined]

                input_fields[to_schema_name(key)] = GraphQLInputField(
                    convert_to_graphql_type(TypeRef(input_.ref, total=total), **kwargs),  # type: ignore[arg-type]
                    default_value=input_.default_value,
                    description=input_.description if input_.description is not Undefined else None,
                    deprecation_reason=input_.deprecation_reason,
                    out_name=key,
                    extensions=input_.extensions,
                )
                continue

            input_fields[to_schema_name(key)] = GraphQLInputField(
                convert_to_graphql_type(TypeRef(evaluated_type, total=total), **kwargs),  # type: ignore[arg-type]
                out_name=key,
            )

        return get_or_create_graphql_input_object_type(
            name=ref.__name__.removesuffix("Type").removesuffix("Input") + "Input",
            fields=input_fields,
            description=description,
        )

    output_fields: dict[str, GraphQLField] = {}
    for key, value in ref.__annotations__.items():
        evaluated_type = eval_type(value, globals_=module_globals)
        resolver = TypedDictFieldResolver(key=key)

        if is_annotated(evaluated_type):
            field = evaluated_type.__metadata__[0]  # type: ignore[attr-defined]

            if isinstance(field, str):
                field = Field(description=field)

            if not isinstance(field, Field):
                raise GraphQLTypedDictAnnotatedIncorrectMetadataError(typed_dict=ref, field=key, expected=Field)

            field.ref = evaluated_type.__args__[0]  # type: ignore[attr-defined]

            output_fields[to_schema_name(key)] = GraphQLField(
                convert_to_graphql_type(TypeRef(field.ref, total=total), **kwargs),  # type: ignore[arg-type]
                resolve=resolver,
                description=field.description if field.description is not Undefined else None,
                deprecation_reason=field.deprecation_reason,
                extensions=field.extensions,
            )
            continue

        output_fields[to_schema_name(key)] = GraphQLField(
            convert_to_graphql_type(TypeRef(evaluated_type, total=total), **kwargs),  # type: ignore[arg-type]
            resolve=resolver,
        )

    return get_or_create_graphql_object_type(
        name=ref.__name__.removesuffix("Type") + "Type",
        fields=output_fields,
        description=description,
    )


@convert_to_graphql_type.register
def _(ref: type[tuple], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not is_namedtuple(ref):
        args = get_flattened_generic_params(ref)
        args = tuple(arg for arg in args if arg is not Ellipsis)

        nullable = types.NoneType in args
        if nullable:
            args = tuple(arg for arg in args if arg is not types.NoneType)

        if len(args) != 1:
            return GraphQLList(GraphQLAny)

        graphql_type = convert_to_graphql_type(args[0], **kwargs)
        if not nullable:
            graphql_type = non_null(graphql_type)

        return GraphQLList(graphql_type)

    module_globals = vars(import_module(ref.__module__))
    is_input = kwargs.get("is_input", False)

    description = convert_to_description(ref)

    if is_input:
        input_fields: dict[str, GraphQLInputField] = {}
        defaults: dict[str, Any] = getattr(ref, "_field_defaults", {})

        for key, value in ref.__annotations__.items():
            evaluated_type = eval_type(value, globals_=module_globals)
            input_type: GraphQLInputType = convert_to_graphql_type(TypeRef(evaluated_type), **kwargs)  # type: ignore[assignment]

            input_fields[to_schema_name(key)] = GraphQLInputField(
                input_type,
                default_value=defaults.get(key, Undefined),
                out_name=key,
            )

        return get_or_create_graphql_input_object_type(
            name=ref.__name__.removesuffix("Type").removesuffix("Input") + "Input",
            fields=input_fields,
            description=description,
        )

    output_fields: dict[str, GraphQLField] = {}
    for key, value in ref.__annotations__.items():
        evaluated_type = eval_type(value, globals_=module_globals)
        output_type: GraphQLOutputType = convert_to_graphql_type(TypeRef(evaluated_type), **kwargs)  # type: ignore[assignment]
        resolver = NamedTupleFieldResolver(attr=key)
        output_fields[to_schema_name(key)] = GraphQLField(output_type, resolve=resolver)

    return get_or_create_graphql_object_type(
        name=ref.__name__.removesuffix("Type") + "Type",
        fields=output_fields,
        description=description,
    )


@convert_to_graphql_type.register
def _(ref: FunctionType, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    is_input = kwargs.get("is_input", False)
    annotation = parse_first_param_type(ref) if is_input else parse_return_annotation(ref)
    return convert_to_graphql_type(annotation, **kwargs)


@convert_to_graphql_type.register
def _(ref: type[AsyncGenerator | AsyncIterator | AsyncIterable], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not hasattr(ref, "__args__"):
        msg = f"Cannot convert {ref!r} to GraphQL type without generic type arguments."
        raise FunctionDispatcherError(msg)

    # When these references are used in Entrypoints, they are for a Subscription Entrypoint.
    # In this case, the output is the yielded type, not the iterable itself.
    # When used in Fields, the reference is a list that loads incrementally, usually using @stream.
    # Not great, perhaps there is a better way to determine whether to use a list or not.
    def maybe_list(gql_type: GraphQLInputType | GraphQLOutputType) -> GraphQLInputType | GraphQLOutputType:
        if kwargs.get("model"):
            return GraphQLNonNull(GraphQLList(gql_type))
        return gql_type

    return_type = ref.__args__[0]  # type: ignore[attr-defined]

    origin = get_origin(return_type)
    if not is_union_origin(origin):
        graphql_type = convert_to_graphql_type(TypeRef(return_type), **kwargs)
        return maybe_list(graphql_type)

    args = get_flattened_generic_params(return_type)
    nullable = types.NoneType in args

    # Returning exceptions can be used to emit errors without closing the subscription.
    args = tuple(arg for arg in args if arg is not types.NoneType and not issubclass(arg, BaseException))

    if len(args) != 1:
        return maybe_list(GraphQLAny)

    graphql_type = convert_to_graphql_type(TypeRef(args[0]), **kwargs)
    if nullable and isinstance(graphql_type, GraphQLNonNull):
        graphql_type = graphql_type.of_type

    return maybe_list(graphql_type)


@convert_to_graphql_type.register
def _(ref: type[asyncio.Future | asyncio.Task], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not hasattr(ref, "__args__"):
        msg = f"Cannot convert {ref!r} to GraphQL type without generic type arguments."
        raise FunctionDispatcherError(msg)

    return_type = ref.__args__[0]  # type: ignore[attr-defined]

    origin = get_origin(return_type)
    if not is_union_origin(origin):
        return convert_to_graphql_type(TypeRef(return_type), **kwargs)

    args = get_flattened_generic_params(return_type)
    nullable = types.NoneType in args

    # Exceptions can be returned by DataLoaders in order to raise errors.
    args = tuple(arg for arg in args if arg is not types.NoneType and not issubclass(arg, BaseException))

    if len(args) != 1:
        return GraphQLAny

    graphql_type = convert_to_graphql_type(TypeRef(args[0]), **kwargs)
    if nullable and isinstance(graphql_type, GraphQLNonNull):
        graphql_type = graphql_type.of_type

    return graphql_type


# --- Model fields -------------------------------------------------------------------------------------------------


@convert_to_graphql_type.register
def _(ref: CharField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if ref.choices is None:
        return GraphQLString

    # Generate a name for an enum based on the field it is used in.
    # This is required, since CharField doesn't know the name of the enum it is used in.
    # Use `TextChoicesField` instead to not get multiple enums in the GraphQL schema for different fields.
    name = ref.model.__name__ + to_pascal_case(ref.name) + "Choices"
    source = f"{ref.model.__name__}.{ref.name}"

    values: dict[str, GraphQLEnumValue] = {
        str(key): GraphQLEnumValue(value=str(key), description=force_str(label)) for key, label in ref.flatchoices
    }

    return _get_or_create_choices_enum(
        name=name,
        values=values,
        description=convert_to_description(ref),
        source=source,
    )


@convert_to_graphql_type.register
def _(_: TextField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLString


@convert_to_graphql_type.register
def _(ref: TextChoicesField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    source = f"{ref.model.__name__}.{ref.name}"
    values: dict[str, GraphQLEnumValue] = {
        str(value.value): GraphQLEnumValue(value=value, description=force_str(value.label))
        for value in ref.choices_enum.__members__.values()
    }

    return _get_or_create_choices_enum(
        name=ref.choices_enum.__name__,
        values=values,
        description=convert_to_description(ref) or convert_to_description(ref.choices_enum),
        source=source,
    )


@convert_to_graphql_type.register
def _(_: BooleanField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLBoolean


@convert_to_graphql_type.register
def _(_: IntegerField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLInt


@convert_to_graphql_type.register
def _(_: BigIntegerField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLBigInt


@convert_to_graphql_type.register
def _(_: FloatField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLFloat


@convert_to_graphql_type.register
def _(_: DecimalField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDecimal


@convert_to_graphql_type.register
def _(_: DateField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDate


@convert_to_graphql_type.register
def _(_: DateTimeField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDateTime


@convert_to_graphql_type.register
def _(_: TimeField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLTime


@convert_to_graphql_type.register
def _(_: DurationField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLDuration


@convert_to_graphql_type.register
def _(_: UUIDField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLUUID


@convert_to_graphql_type.register
def _(_: EmailField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLEmail


@convert_to_graphql_type.register
def _(_: IPAddressField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLIPv4


@convert_to_graphql_type.register
def _(ref: GenericIPAddressField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if ref.protocol.lower() == "ipv4":
        return GraphQLIPv4
    if ref.protocol.lower() == "ipv6":
        return GraphQLIPv6
    return GraphQLIP


@convert_to_graphql_type.register
def _(_: URLField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLURL


@convert_to_graphql_type.register
def _(_: BinaryField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLBase64


@convert_to_graphql_type.register
def _(_: JSONField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLJSON


@convert_to_graphql_type.register
def _(_: FileField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLFile


@convert_to_graphql_type.register
def _(_: ImageField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLImage


@convert_to_graphql_type.register
def _(ref: OneToOneField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.target_field, **kwargs)


@convert_to_graphql_type.register
def _(ref: ForeignKey, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.target_field, **kwargs)


@convert_to_graphql_type.register
def _(ref: ManyToManyField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    type_ = convert_to_graphql_type(ref.target_field, **kwargs)
    return GraphQLList(GraphQLNonNull(type_))


@convert_to_graphql_type.register
def _(ref: OneToOneRel, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.target_field, **kwargs)


@convert_to_graphql_type.register
def _(ref: ManyToOneRel, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    type_ = convert_to_graphql_type(ref.target_field, **kwargs)
    return GraphQLList(GraphQLNonNull(type_))


@convert_to_graphql_type.register
def _(ref: ManyToManyRel, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    type_ = convert_to_graphql_type(ref.target_field, **kwargs)
    return GraphQLList(GraphQLNonNull(type_))


@convert_to_graphql_type.register
def _(ref: GenericForeignKey, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not kwargs.get("is_input"):
        field: ModelField = ref.model._meta.get_field(ref.fk_field)
        return convert_to_graphql_type(field, **kwargs)

    fk_field_name = to_pascal_case(ref.name)
    input_object_name = f"{ref.model.__name__}{fk_field_name}Input"

    related_models = [field.model for field in generic_relations_for_generic_foreign_key(ref)]

    def fields() -> dict[str, GraphQLInputField]:
        field_map: dict[str, GraphQLInputField] = {}

        for model in related_models:
            schema_name = f"{ref.model.__name__}{fk_field_name}{model.__name__}Input"

            MutationTypeMeta.__model__ = model

            class RelatedMutation(MutationType, kind="related", schema_name=schema_name): ...  # type: ignore[misc,arg-type]  # pragma: no cover

            field_name = to_camel_case(model.__name__)
            input_type = RelatedMutation.__input_type__()

            field_map[field_name] = GraphQLInputField(input_type)

        return field_map

    return get_or_create_graphql_input_object_type(
        name=input_object_name,
        fields=FunctionEqualityWrapper(fields, context=ref),
        is_one_of=True,
    )


@convert_to_graphql_type.register
def _(ref: GenericRelation, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    object_id_field = ref.related_model._meta.get_field(ref.object_id_field_name)  # type: ignore[union-attr]
    type_ = convert_to_graphql_type(object_id_field, **kwargs)
    return GraphQLList(type_)


@convert_to_graphql_type.register
def _(ref: GenericRel, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.field)


# Postgres fields
with suppress(ImportError):  # pragma: no cover
    from django.contrib.postgres.fields import ArrayField, HStoreField

    @convert_to_graphql_type.register
    def _(_: HStoreField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
        return GraphQLJSON

    @convert_to_graphql_type.register
    def _(ref: ArrayField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
        inner_type = convert_to_graphql_type(ref.base_field, **kwargs)
        if not ref.base_field.null:
            inner_type = non_null(inner_type)
        return GraphQLList(inner_type)


@convert_to_graphql_type.register
def _(ref: GeneratedField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.output_field, **kwargs)


# --- Django ORM ---------------------------------------------------------------------------------------------------


@convert_to_graphql_type.register
def _(ref: type[Model], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref._meta.pk, **kwargs)


@convert_to_graphql_type.register
def _(ref: F, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    model: type[Model] = kwargs["model"]
    model_field = get_model_field(model=model, lookup=ref.name)
    return convert_to_graphql_type(model_field, **kwargs)


@convert_to_graphql_type.register
def _(_: Q, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return GraphQLBoolean


@convert_to_graphql_type.register
def _(ref: CombinableExpression, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.output_field, **kwargs)


@convert_to_graphql_type.register
def _(ref: DeferredAttribute | ForwardManyToOneDescriptor, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.field, **kwargs)


@convert_to_graphql_type.register
def _(ref: ReverseManyToOneDescriptor, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.rel, **kwargs)


@convert_to_graphql_type.register
def _(ref: ReverseOneToOneDescriptor, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.related, **kwargs)


@convert_to_graphql_type.register
def _(ref: ManyToManyDescriptor, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.rel if ref.reverse else ref.field, **kwargs)


# --- GraphQL types ------------------------------------------------------------------------------------------------


@convert_to_graphql_type.register
def _(
    ref: (
        GraphQLScalarType
        | GraphQLObjectType
        | GraphQLInputObjectType
        | GraphQLInterfaceType
        | GraphQLUnionType
        | GraphQLEnumType
        | GraphQLList
        | GraphQLNonNull
    ),
    **kwargs: Any,
) -> GraphQLInputType | GraphQLOutputType:
    return ref


# --- Custom types -------------------------------------------------------------------------------------------------


@convert_to_graphql_type.register
def _(ref: type[QueryType], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return ref.__output_type__()


@convert_to_graphql_type.register
def _(ref: type[MutationType], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if not kwargs.get("is_input"):
        return ref.__output_type__()

    return ref.__input_type__()


@convert_to_graphql_type.register
def _(ref: type[UnionType], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return ref.__union_type__()


@convert_to_graphql_type.register
def _(ref: LazyRelation, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    with suppress(RegistryMissingTypeError):
        return convert_to_graphql_type(ref.get_type(), **kwargs)
    return convert_to_graphql_type(ref.field, **kwargs)


@convert_to_graphql_type.register
def _(ref: LazyGenericForeignKey, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    name = ref.field.model.__name__ + to_pascal_case(ref.field.name)

    type(UnionType).__query_types__ = ref.get_types()

    class GenericUnion(UnionType, schema_name=name): ...  # type: ignore[misc,arg-type]  # pragma: no cover

    return convert_to_graphql_type(GenericUnion)


@convert_to_graphql_type.register
def _(ref: LazyLambda, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.callback(), **kwargs)


@convert_to_graphql_type.register
def _(ref: TypeRef, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    value = convert_to_graphql_type(ref.value, **kwargs)
    nullable = parse_is_nullable(ref.value, is_input=kwargs.get("is_input", False), total=ref.total)
    if not nullable:
        value = non_null(value)
    return value


@convert_to_graphql_type.register
def _(ref: MaybeManyOrNonNull, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    value = convert_to_graphql_type(ref.value, **kwargs)

    # Note that order matters here!

    if ref.nullable is True and isinstance(value, GraphQLNonNull):
        value = value.of_type

    if ref.many is True and (
        not isinstance(value, GraphQLList)
        and not (isinstance(value, GraphQLNonNull) and isinstance(value.of_type, GraphQLList))
    ):
        value = non_null(value)
        value = GraphQLList(value)

    if ref.nullable is False:
        value = non_null(value)

    return value


@convert_to_graphql_type.register
def _(ref: UnionFilterRef, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    kwargs["model"] = ref.models[0]
    return convert_to_graphql_type(ref.ref, **kwargs)


@convert_to_graphql_type.register
def _(ref: type[Calculation], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(TypeRef(ref.__returns__), **kwargs)


@convert_to_graphql_type.register
def _(ref: LookupRef, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    kwargs["default_type"] = convert_to_graphql_type(ref.ref, **kwargs)
    return convert_lookup_to_graphql_type(ref.lookup, **kwargs)


@convert_to_graphql_type.register
def _(ref: Connection, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    ref_type: type[UnionType | InterfaceType | QueryType]
    if ref.union_type is not None:
        ref_type = ref.union_type  # type: ignore[assignment]
    elif ref.interface_type is not None:
        ref_type = ref.interface_type  # type: ignore[assignment]
    else:
        ref_type = ref.query_type  # type: ignore[assignment]

    def edge_fields() -> dict[str, GraphQLField]:
        return {
            "cursor": GraphQLField(
                GraphQLNonNull(GraphQLString),
                description="A value identifying this edge for pagination purposes.",
            ),
            "node": GraphQLField(
                convert_to_graphql_type(ref_type, **kwargs),  # type: ignore[arg-type]
                description="An item in the connection.",
            ),
        }

    EdgeType = get_or_create_graphql_object_type(  # noqa: N806
        name=f"{ref_type.__schema_name__}Edge",
        description="An object describing an item in the connection.",
        fields=FunctionEqualityWrapper(edge_fields, context=ref),
        extensions={
            undine_settings.CONNECTION_EXTENSIONS_KEY: ref,
        },
    )

    return get_or_create_graphql_object_type(
        name=f"{ref_type.__schema_name__}Connection",
        description="A connection to a list of items.",
        fields={
            undine_settings.TOTAL_COUNT_PARAM_NAME: GraphQLField(
                GraphQLNonNull(GraphQLInt),
                description="Total number of items in the connection.",
            ),
            "pageInfo": GraphQLField(
                GraphQLNonNull(PageInfoType),
                description="Information about the current state of the pagination.",
            ),
            "edges": GraphQLField(
                GraphQLList(EdgeType),
                description="The items in the connection.",
            ),
        },
        extensions={
            undine_settings.CONNECTION_EXTENSIONS_KEY: ref,
        },
    )


@convert_to_graphql_type.register
def _(ref: OffsetPagination, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    if ref.union_type is not None:
        return convert_to_graphql_type(ref.union_type, **kwargs)
    if ref.interface_type is not None:
        return convert_to_graphql_type(ref.interface_type, **kwargs)
    return convert_to_graphql_type(ref.query_type, **kwargs)


@convert_to_graphql_type.register
def _(ref: type[InterfaceType], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return ref.__interface__()


@convert_to_graphql_type.register
def _(ref: InterfaceField, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return ref.ref


@convert_to_graphql_type.register
def _(ref: QueryTypeSignalSubscription, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return convert_to_graphql_type(ref.query_type, **kwargs)


@convert_to_graphql_type.register
def _(ref: type[FederationType], **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
    return ref.__output_type__()


@convert_to_graphql_type.register
def _(ref: EntitiesRef, **kwargs: Any) -> GraphQLOutputType:
    return GraphQLList(ref.entity_union)


with suppress(ImportError):  # pragma: no cover
    from undine.db.full_text_search import PostgresFTS

    @convert_to_graphql_type.register
    def _(_: PostgresFTS, **kwargs: Any) -> GraphQLInputType | GraphQLOutputType:
        return GraphQLString


def _get_or_create_choices_enum(
    *,
    name: str,
    values: dict[str, GraphQLEnumValue],
    description: str | None,
    source: str,
) -> GraphQLEnumType:
    for key in values:
        _validate_enum_value_name(key, source=source)

    try:
        return get_or_create_graphql_enum(
            name=name,
            values=values,
            description=description,
        )
    except GraphQLDuplicateTypeError:
        existing = GRAPHQL_REGISTRY[name]
        raise GraphQLChoicesEnumNameCollisionError(
            name=name,
            source_new=source,
            source_existing=_describe_enum_source(existing),
        ) from None


def _validate_enum_value_name(key: str, *, source: str) -> None:
    try:
        assert_enum_value_name(key)
    except GraphQLError:
        raise InvalidGraphQLEnumChoiceKeyError(key=key, source=source) from None


def _describe_enum_source(existing: object) -> str:
    if isinstance(existing, GraphQLEnumType):
        if existing.description:
            return f"{existing.name} ({existing.description})"
        return existing.name
    return repr(existing)
