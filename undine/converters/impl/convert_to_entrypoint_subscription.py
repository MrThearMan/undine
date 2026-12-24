from __future__ import annotations

import inspect
from types import FunctionType
from typing import Any

from graphql import GraphQLFieldResolver

from undine.converters import convert_to_entrypoint_subscription
from undine.entrypoint import Entrypoint
from undine.resolvers.subscription import (
    FunctionSubscriptionResolver,
    ModelDeleteSubscriptionResolver,
    ModelSaveSubscriptionResolver,
)
from undine.subscriptions.signals import ModelDeleteSubscription, ModelSaveSubscription


@convert_to_entrypoint_subscription.register
def _(_: Any, **kwargs: Any) -> GraphQLFieldResolver | None:
    # Don't create a subscription resolver for any Entrypoint reference that is not used for subscriptions
    return None


@convert_to_entrypoint_subscription.register
def _(ref: FunctionType, **kwargs: Any) -> GraphQLFieldResolver | None:
    if not inspect.isasyncgenfunction(ref) and not inspect.iscoroutinefunction(ref):
        return None

    # We don't know if the function submitted here is actually for a subscription,
    # or if it returns something that can be used for subscriptions,
    # but there is no harm in creating the resolver anyway.
    caller: Entrypoint = kwargs["caller"]
    return FunctionSubscriptionResolver(func=ref, entrypoint=caller)


@convert_to_entrypoint_subscription.register
def _(ref: ModelSaveSubscription, **kwargs: Any) -> GraphQLFieldResolver | None:
    caller: Entrypoint = kwargs["caller"]
    return ModelSaveSubscriptionResolver(subscription=ref, entrypoint=caller)


@convert_to_entrypoint_subscription.register
def _(ref: ModelDeleteSubscription, **kwargs: Any) -> GraphQLFieldResolver | None:
    caller: Entrypoint = kwargs["caller"]
    return ModelDeleteSubscriptionResolver(subscription=ref, entrypoint=caller)
