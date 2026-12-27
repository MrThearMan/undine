from __future__ import annotations

import inspect
from collections.abc import AsyncIterable
from types import FunctionType
from typing import Any

from graphql import GraphQLFieldResolver

from undine.converters import convert_to_entrypoint_resolver
from undine.core.reflection import get_origin_or_noop, is_subclass
from undine.entrypoint import Entrypoint
from undine.exceptions import InvalidEntrypointMutationTypeError
from undine.federation.entities import EntitiesRef, EntitiesResolver
from undine.mutation.mutation_type import MutationType
from undine.parsers.parse_annotations import parse_return_annotation
from undine.query.interface_type import InterfaceType
from undine.query.pagination import OffsetPagination
from undine.query.query_type import QueryType
from undine.query.union_type import UnionType
from undine.relay import Connection, Node
from undine.resolvers.mutation.mutation_type import (
    BulkCreateResolver,
    BulkDeleteResolver,
    BulkUpdateResolver,
    CreateResolver,
    DeleteResolver,
    UpdateResolver,
)
from undine.resolvers.query.interface_type import InterfaceTypeConnectionResolver, InterfaceTypeResolver
from undine.resolvers.query.query_type import QueryTypeManyResolver, QueryTypeSingleResolver
from undine.resolvers.query.relay import ConnectionResolver, NodeResolver
from undine.resolvers.query.simple import EntrypointFunctionResolver
from undine.resolvers.query.union_type import UnionTypeConnectionResolver, UnionTypeResolver
from undine.resolvers.subscription import SubscriptionValueResolver
from undine.subscription.signals import SignalSubscription
from undine.typing import MutationKind


@convert_to_entrypoint_resolver.register
def _(ref: FunctionType, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]
    if inspect.isasyncgenfunction(ref):
        return SubscriptionValueResolver()

    if inspect.iscoroutinefunction(ref):
        ann = parse_return_annotation(ref)
        origin = get_origin_or_noop(ann)
        if is_subclass(origin, AsyncIterable):
            return SubscriptionValueResolver()

    return EntrypointFunctionResolver(func=ref, entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(ref: type[QueryType], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]
    if caller.many:
        return QueryTypeManyResolver(query_type=ref, entrypoint=caller)
    return QueryTypeSingleResolver(query_type=ref, entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(ref: type[MutationType], **kwargs: Any) -> GraphQLFieldResolver:  # noqa: PLR0911
    caller: Entrypoint = kwargs["caller"]

    match ref.__kind__:
        case MutationKind.create:
            if caller.many:
                return BulkCreateResolver(mutation_type=ref, entrypoint=caller)
            return CreateResolver(mutation_type=ref, entrypoint=caller)

        case MutationKind.update:
            if caller.many:
                return BulkUpdateResolver(mutation_type=ref, entrypoint=caller)
            return UpdateResolver(mutation_type=ref, entrypoint=caller)

        case MutationKind.delete:
            if caller.many:
                return BulkDeleteResolver(mutation_type=ref, entrypoint=caller)
            return DeleteResolver(mutation_type=ref, entrypoint=caller)

        case MutationKind.custom:
            if "pk" in ref.__input_map__:
                if caller.many:
                    return BulkUpdateResolver(mutation_type=ref, entrypoint=caller)
                return UpdateResolver(mutation_type=ref, entrypoint=caller)

            if caller.many:
                return BulkCreateResolver(mutation_type=ref, entrypoint=caller)
            return CreateResolver(mutation_type=ref, entrypoint=caller)

        case _:
            raise InvalidEntrypointMutationTypeError(ref=ref, kind=ref.__kind__)


@convert_to_entrypoint_resolver.register
def _(ref: type[UnionType], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]
    return UnionTypeResolver(union_type=ref, entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(ref: Connection, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]

    if ref.union_type is not None:
        return UnionTypeConnectionResolver(connection=ref, entrypoint=caller)

    if ref.interface_type is not None:
        return InterfaceTypeConnectionResolver(connection=ref, entrypoint=caller)

    return ConnectionResolver(connection=ref, entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(ref: OffsetPagination, **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]

    if ref.union_type is not None:
        return UnionTypeResolver(union_type=ref.union_type, entrypoint=caller)  # type: ignore[arg-type]

    if ref.interface_type is not None:
        return InterfaceTypeResolver(interface_type=ref.interface_type, entrypoint=caller)

    return QueryTypeManyResolver(query_type=ref.query_type, entrypoint=caller)  # type: ignore[arg-type]


@convert_to_entrypoint_resolver.register
def _(_: type[Node], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]
    return NodeResolver(entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(ref: type[InterfaceType], **kwargs: Any) -> GraphQLFieldResolver:
    caller: Entrypoint = kwargs["caller"]
    return InterfaceTypeResolver(interface_type=ref, entrypoint=caller)


@convert_to_entrypoint_resolver.register
def _(_: SignalSubscription, **kwargs: Any) -> GraphQLFieldResolver:
    return SubscriptionValueResolver()


@convert_to_entrypoint_resolver.register
def _(ref: EntitiesRef, **kwargs: Any) -> GraphQLFieldResolver:
    return EntitiesResolver(ref=ref)
