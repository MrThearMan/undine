from __future__ import annotations

from types import FunctionType
from typing import Any

from graphql import GraphQLType, UndefinedType

from undine.converters import convert_to_entrypoint_ref, is_many
from undine.entrypoint import Entrypoint
from undine.exceptions import FunctionDispatcherError, MissingEntrypointRefError
from undine.federation.entities import EntitiesRef
from undine.mutation.mutation_type import MutationType
from undine.parsers.parse_nullability import parse_is_nullable
from undine.query.interface_type import InterfaceType
from undine.query.pagination import OffsetPagination
from undine.query.query_type import QueryType
from undine.query.union_type import UnionType
from undine.relay import Connection, Node
from undine.settings import undine_settings
from undine.subscriptions.signals import SignalSubscription


@convert_to_entrypoint_ref.register
def _(_: UndefinedType, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    raise MissingEntrypointRefError(name=caller.name, cls=caller.root_type)


@convert_to_entrypoint_ref.register
def _(ref: FunctionType, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = is_many(ref, model=None, name=caller.name)
    caller.nullable = parse_is_nullable(ref)
    return ref


@convert_to_entrypoint_ref.register
def _(ref: type[QueryType], **kwargs: Any) -> Any:
    return ref


@convert_to_entrypoint_ref.register
def _(ref: type[MutationType], **kwargs: Any) -> Any:
    return ref


@convert_to_entrypoint_ref.register
def _(ref: type[UnionType], **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = True
    return ref


@convert_to_entrypoint_ref.register
def _(ref: type[InterfaceType], **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = True
    return ref


@convert_to_entrypoint_ref.register
def _(ref: type[Node], **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = False
    return ref


@convert_to_entrypoint_ref.register
def _(ref: Connection, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = False
    caller.extensions[undine_settings.CONNECTION_EXTENSIONS_KEY] = ref
    return ref


@convert_to_entrypoint_ref.register
def _(ref: OffsetPagination, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = True
    caller.extensions[undine_settings.OFFSET_PAGINATION_EXTENSIONS_KEY] = ref
    return ref


@convert_to_entrypoint_ref.register
def _(ref: SignalSubscription, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    caller.many = False
    return ref


@convert_to_entrypoint_ref.register
def _(ref: GraphQLType, **kwargs: Any) -> Any:
    caller: Entrypoint = kwargs["caller"]
    if caller.resolver_func is None:
        msg = "Entrypoints that return GraphQL type must have a resolver function."
        raise FunctionDispatcherError(msg)
    return ref


@convert_to_entrypoint_ref.register
def _(ref: EntitiesRef, **kwargs: Any) -> Any:
    return ref
