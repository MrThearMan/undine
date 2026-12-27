from __future__ import annotations

from contextlib import suppress
from types import FunctionType
from typing import Any

from django.contrib.contenttypes.fields import GenericForeignKey
from django.db.models import F, Q
from graphql import (
    GraphQLArgument,
    GraphQLArgumentMap,
    GraphQLInputType,
    GraphQLInt,
    GraphQLList,
    GraphQLNonNull,
    GraphQLString,
    GraphQLType,
)

from undine.converters import convert_to_graphql_argument_map, convert_to_graphql_type
from undine.converters.refs import LazyLambda, TypeRef
from undine.core.text import get_docstring, to_schema_name
from undine.db.meta import get_model_field
from undine.exceptions import (
    InterfaceTypeModelsDifferentError,
    InterfaceTypeRequiresMultipleModelsError,
    RegistryMissingTypeError,
)
from undine.federation import FederationType
from undine.federation.entities import EntitiesRef
from undine.federation.scalars import FederationAnyScalar
from undine.gql.types import non_null
from undine.mutation.mutation_type import MutationType
from undine.parsers.parse_annotations import parse_parameters
from undine.parsers.parse_docstring import docstring_parser
from undine.parsers.parse_nullability import parse_is_nullable
from undine.query.calculation import Calculation
from undine.query.interface_type import InterfaceField, InterfaceType
from undine.query.pagination import OffsetPagination
from undine.query.query_type import LazyGenericForeignKey, LazyRelation, QueryType
from undine.query.union_type import UnionType
from undine.relay import Connection, Node
from undine.settings import undine_settings
from undine.subscriptions.signals import SignalSubscription
from undine.typing import CombinableExpression, ModelField, RelatedField

# --- Python types -------------------------------------------------------------------------------------------------


@convert_to_graphql_argument_map.register
def _(ref: FunctionType, **kwargs: Any) -> GraphQLArgumentMap:
    params = parse_parameters(ref)
    docstring = get_docstring(ref)
    arg_descriptions = docstring_parser.parse_arg_descriptions(docstring)
    deprecation_descriptions = docstring_parser.parse_deprecations(docstring)

    arguments: GraphQLArgumentMap = {}
    kwargs["is_input"] = True
    for param in params:
        graphql_type = convert_to_graphql_type(param.annotation, **kwargs)
        nullable = parse_is_nullable(param.annotation)
        if not nullable:
            graphql_type = non_null(graphql_type)

        arguments[to_schema_name(param.name)] = GraphQLArgument(
            graphql_type,  # type: ignore[arg-type]
            default_value=param.default_value,
            description=arg_descriptions.get(param.name),
            deprecation_reason=deprecation_descriptions.get(param.name),
            out_name=param.name,
        )

    return arguments


# --- Model fields -------------------------------------------------------------------------------------------------


@convert_to_graphql_argument_map.register
def _(_: ModelField | CombinableExpression | F | Q, **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register
def _(_: RelatedField, **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register  # Required for Django<5.1
def _(_: GenericForeignKey, **kwargs: Any) -> GraphQLArgumentMap:  # pragma: no cover
    return {}


# --- Custom types -------------------------------------------------------------------------------------------------


@convert_to_graphql_argument_map.register
def _(ref: type[QueryType], **kwargs: Any) -> GraphQLArgumentMap:
    if not kwargs["many"]:
        if not kwargs.get("entrypoint"):
            return {}

        field = get_model_field(model=ref.__model__, lookup="pk")
        input_type = convert_to_graphql_type(field, model=ref.__model__)
        input_type = non_null(input_type)
        # Model fields are converted to input types when used for arguments.
        return {"pk": GraphQLArgument(input_type, out_name="pk")}  # type: ignore[arg-type]

    arguments: GraphQLArgumentMap = {}

    if ref.__filterset__:
        input_type = ref.__filterset__.__input_type__()
        arguments[undine_settings.QUERY_TYPE_FILTER_INPUT_KEY] = GraphQLArgument(input_type)

    if ref.__orderset__:
        enum_type = ref.__orderset__.__enum_type__()
        input_type = GraphQLList(GraphQLNonNull(enum_type))
        arguments[undine_settings.QUERY_TYPE_ORDER_INPUT_KEY] = GraphQLArgument(input_type)

    return arguments


@convert_to_graphql_argument_map.register
def _(ref: type[MutationType], **kwargs: Any) -> GraphQLArgumentMap:
    input_type = ref.__input_type__()

    arguments: GraphQLArgumentMap = {}

    arg_type: GraphQLInputType = GraphQLNonNull(input_type)
    if kwargs["many"]:
        arg_type = GraphQLNonNull(GraphQLList(arg_type))

    arguments[undine_settings.MUTATION_INPUT_DATA_KEY] = GraphQLArgument(arg_type)
    return arguments


@convert_to_graphql_argument_map.register
def _(ref: type[UnionType], **kwargs: Any) -> GraphQLArgumentMap:
    kwargs["many"] = True

    arguments: GraphQLArgumentMap = {}

    for model, query_type in ref.__query_types_by_model__.items():
        args = convert_to_graphql_argument_map(query_type, **kwargs)

        if undine_settings.QUERY_TYPE_FILTER_INPUT_KEY in args:
            filter_key = f"{undine_settings.QUERY_TYPE_FILTER_INPUT_KEY}{model.__name__}"
            arguments[filter_key] = args[undine_settings.QUERY_TYPE_FILTER_INPUT_KEY]

        if undine_settings.QUERY_TYPE_ORDER_INPUT_KEY in args:
            order_by_key = f"{undine_settings.QUERY_TYPE_ORDER_INPUT_KEY}{model.__name__}"
            arguments[order_by_key] = args[undine_settings.QUERY_TYPE_ORDER_INPUT_KEY]

    if ref.__filterset__:
        input_type = ref.__filterset__.__input_type__()
        arguments[undine_settings.QUERY_TYPE_FILTER_INPUT_KEY] = GraphQLArgument(input_type)

    if ref.__orderset__:
        enum_type = ref.__orderset__.__enum_type__()
        input_type = GraphQLList(GraphQLNonNull(enum_type))  # type: ignore[assignment]
        arguments[undine_settings.QUERY_TYPE_ORDER_INPUT_KEY] = GraphQLArgument(input_type)

    return arguments


@convert_to_graphql_argument_map.register
def _(ref: LazyRelation, **kwargs: Any) -> GraphQLArgumentMap:
    with suppress(RegistryMissingTypeError):
        return convert_to_graphql_argument_map(ref.get_type(), **kwargs)
    return convert_to_graphql_argument_map(ref.field, **kwargs)


@convert_to_graphql_argument_map.register
def _(_: LazyGenericForeignKey, **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register
def _(ref: LazyLambda, **kwargs: Any) -> GraphQLArgumentMap:
    return convert_to_graphql_argument_map(ref.callback(), **kwargs)


@convert_to_graphql_argument_map.register
def _(_: TypeRef, **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register
def _(ref: type[Calculation], **kwargs: Any) -> GraphQLArgumentMap:
    arguments: GraphQLArgumentMap = {}

    for arg in ref.__arguments__.values():
        arguments[arg.schema_name] = arg.as_graphql_argument()

    return arguments


@convert_to_graphql_argument_map.register
def _(ref: Connection, **kwargs: Any) -> GraphQLArgumentMap:
    kwargs["many"] = True

    if ref.union_type is not None:
        arguments = convert_to_graphql_argument_map(ref.union_type, **kwargs)
    elif ref.interface_type is not None:
        arguments = convert_to_graphql_argument_map(ref.interface_type, **kwargs)
    else:
        arguments = convert_to_graphql_argument_map(ref.query_type, **kwargs)

    return {
        "after": GraphQLArgument(
            GraphQLString,
            description="Only return items in the connection that come after this cursor.",
            out_name="after",
        ),
        "before": GraphQLArgument(
            GraphQLString,
            description="Only return items in the connection that come before this cursor.",
            out_name="before",
        ),
        "first": GraphQLArgument(
            GraphQLInt,
            description="Number of items to return from the start.",
            out_name="first",
        ),
        "last": GraphQLArgument(
            GraphQLInt,
            description="Number of items to return from the end (after evaluating first).",
            out_name="last",
        ),
        **arguments,
    }


@convert_to_graphql_argument_map.register
def _(ref: OffsetPagination, **kwargs: Any) -> GraphQLArgumentMap:
    kwargs["many"] = True

    if ref.union_type is not None:
        arguments = convert_to_graphql_argument_map(ref.union_type, **kwargs)
    elif ref.interface_type is not None:
        arguments = convert_to_graphql_argument_map(ref.interface_type, **kwargs)
    else:
        arguments = convert_to_graphql_argument_map(ref.query_type, **kwargs)

    return {
        "offset": GraphQLArgument(
            GraphQLInt,
            description="Number of items to skip from the start.",
            out_name="offset",
        ),
        "limit": GraphQLArgument(
            GraphQLInt,
            description="Maximum number of items to return from the start (after applying offset).",
            out_name="limit",
        ),
        **arguments,
    }


@convert_to_graphql_argument_map.register
def _(ref: type[InterfaceType], **kwargs: Any) -> GraphQLArgumentMap:
    kwargs["many"] = True

    arguments: GraphQLArgumentMap = {}

    concrete_implementations = ref.__concrete_implementations__()
    models_on_interface_type = {query_type.__model__ for query_type in concrete_implementations}

    for query_type in concrete_implementations:
        model = query_type.__model__
        args = convert_to_graphql_argument_map(query_type, **kwargs)

        if undine_settings.QUERY_TYPE_FILTER_INPUT_KEY in args:
            filter_key = f"{undine_settings.QUERY_TYPE_FILTER_INPUT_KEY}{model.__name__}"
            arguments[filter_key] = args[undine_settings.QUERY_TYPE_FILTER_INPUT_KEY]

        if undine_settings.QUERY_TYPE_ORDER_INPUT_KEY in args:
            order_by_key = f"{undine_settings.QUERY_TYPE_ORDER_INPUT_KEY}{model.__name__}"
            arguments[order_by_key] = args[undine_settings.QUERY_TYPE_ORDER_INPUT_KEY]

    if ref.__filterset__:
        models_on_filterset = set(ref.__filterset__.__models__)
        if len(models_on_filterset) == 1:
            raise InterfaceTypeRequiresMultipleModelsError(kind="FilterSet")

        if models_on_interface_type != models_on_filterset:
            raise InterfaceTypeModelsDifferentError(kind="FilterSet")

        input_type = ref.__filterset__.__input_type__()
        arguments[undine_settings.QUERY_TYPE_FILTER_INPUT_KEY] = GraphQLArgument(input_type)

    if ref.__orderset__:
        models_on_orderset = set(ref.__orderset__.__models__)
        if len(models_on_orderset) == 1:
            raise InterfaceTypeRequiresMultipleModelsError(kind="OrderSet")

        if models_on_interface_type != models_on_orderset:
            raise InterfaceTypeModelsDifferentError(kind="OrderSet")

        enum_type = ref.__orderset__.__enum_type__()
        input_type = GraphQLList(GraphQLNonNull(enum_type))  # type: ignore[assignment]
        arguments[undine_settings.QUERY_TYPE_ORDER_INPUT_KEY] = GraphQLArgument(input_type)

    return arguments


@convert_to_graphql_argument_map.register
def _(ref: InterfaceField, **kwargs: Any) -> GraphQLArgumentMap:
    return ref.get_field_arguments()  # type: ignore[return-value]


@convert_to_graphql_argument_map.register
def _(ref: type[Node], **kwargs: Any) -> GraphQLArgumentMap:
    return {
        ref.id.schema_name: GraphQLArgument(
            ref.id.get_field_type(),  # type: ignore[arg-type,arg-type]
            description=ref.id.description,
            out_name=ref.id.name,
        ),
    }


@convert_to_graphql_argument_map.register
def _(_: SignalSubscription, **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register
def _(_: type[FederationType], **kwargs: Any) -> GraphQLArgumentMap:
    return {}


@convert_to_graphql_argument_map.register
def _(_: EntitiesRef, **kwargs: Any) -> GraphQLArgumentMap:
    return {
        "representations": GraphQLArgument(GraphQLNonNull(GraphQLList(GraphQLNonNull(FederationAnyScalar)))),
    }


# --- GraphQL types ------------------------------------------------------------------------------------------------


@convert_to_graphql_argument_map.register
def _(_: GraphQLType, **kwargs: Any) -> GraphQLArgumentMap:
    return {}
