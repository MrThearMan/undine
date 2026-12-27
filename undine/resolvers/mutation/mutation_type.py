from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.db.models import Model, Q
from graphql import Undefined

from undine.core.reflection import as_coroutine_func_if_not
from undine.db.constraints import convert_integrity_errors
from undine.db.instances import (
    get_default_manager,
    get_instance_or_raise,
    get_instances_or_raise,
    get_pks_from_list_of_dicts,
)
from undine.exceptions import GraphQLMissingLookupFieldError
from undine.gql.info import pre_evaluate_request_user
from undine.mutation.counter import add_mutated_instances, check_mutation_instance_limit
from undine.resolvers.mutation.pre_mutation import (
    pre_mutation,
    pre_mutation_async,
    pre_mutation_many,
    pre_mutation_many_async,
)
from undine.resolvers.query.query_type import QueryTypeManyResolver, QueryTypeSingleResolver
from undine.settings import undine_settings

if TYPE_CHECKING:
    from graphql.pyutils import AwaitableOrValue

    from undine.entrypoint import Entrypoint
    from undine.mutation.mutation_type import MutationType
    from undine.query.query_type import QueryType
    from undine.typing import GQLInfo

__all__ = [
    "BulkCreateResolver",
    "BulkDeleteResolver",
    "BulkUpdateResolver",
    "CreateResolver",
    "DeleteResolver",
    "UpdateResolver",
]


# Single


@dataclasses.dataclass(frozen=True, slots=True)
class CreateResolver[T: Model]:
    """Resolves a mutation for creating a model instance."""

    mutation_type: type[MutationType[T]]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[T | None]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    @property
    def query_type(self) -> type[QueryType[T]]:
        return self.mutation_type.__query_type__()

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> T | None:
        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        instance = self.model()
        pre_mutation(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            instance = self.mutation_type.__mutate__(instance=instance, info=info, input_data=input_data)

        if isinstance(instance, Model):
            self.mutation_type.__after__(instance=instance, info=info, input_data=input_data)  # type: ignore[arg-type]

            resolver = QueryTypeSingleResolver(query_type=self.query_type, entrypoint=self.entrypoint)
            return resolver.run_sync(root, info, pk=instance.pk)

        return instance

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> T | None:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        instance = self.model()
        await pre_mutation_async(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        mutate_func = as_coroutine_func_if_not(self.mutation_type.__mutate__)

        with convert_integrity_errors():
            instance = await mutate_func(instance=instance, info=info, input_data=input_data)

        if isinstance(instance, Model):
            after_func = as_coroutine_func_if_not(self.mutation_type.__after__)
            await after_func(instance=instance, info=info, input_data=input_data)

            resolver = QueryTypeSingleResolver(query_type=self.query_type, entrypoint=self.entrypoint)
            return await resolver.run_async(root, info, pk=instance.pk)

        return instance


@dataclasses.dataclass(frozen=True, slots=True)
class UpdateResolver[T: Model]:
    """Resolves a mutation for updating a model instance."""

    mutation_type: type[MutationType[T]]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[T | None]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    @property
    def query_type(self) -> type[QueryType[T]]:
        return self.mutation_type.__query_type__()

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> T | None:
        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        if "pk" not in input_data:
            raise GraphQLMissingLookupFieldError(model=self.model, key="pk")

        instance = get_instance_or_raise(model=self.model, pk=input_data["pk"])

        pre_mutation(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            instance = self.mutation_type.__mutate__(instance=instance, info=info, input_data=input_data)

        if isinstance(instance, Model):
            self.mutation_type.__after__(instance=instance, info=info, input_data=input_data)  # type: ignore[arg-type]

            resolver = QueryTypeSingleResolver(query_type=self.query_type, entrypoint=self.entrypoint)
            return resolver.run_sync(root, info, pk=instance.pk)

        return instance

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> T | None:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        if "pk" not in input_data:
            raise GraphQLMissingLookupFieldError(model=self.model, key="pk")

        instance = await sync_to_async(get_instance_or_raise)(model=self.model, pk=input_data["pk"])
        await pre_mutation_async(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        mutate_func = as_coroutine_func_if_not(self.mutation_type.__mutate__)

        with convert_integrity_errors():
            instance = await mutate_func(instance=instance, info=info, input_data=input_data)

        if isinstance(instance, Model):
            after_func = as_coroutine_func_if_not(self.mutation_type.__after__)
            await after_func(instance=instance, info=info, input_data=input_data)

            resolver = QueryTypeSingleResolver(query_type=self.query_type, entrypoint=self.entrypoint)
            return await resolver.run_async(root, info, pk=instance.pk)

        return instance


@dataclasses.dataclass(frozen=True, slots=True)
class DeleteResolver[T: Model]:
    """Resolves a mutation for deleting a model instance."""

    mutation_type: type[MutationType]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[SimpleNamespace]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> SimpleNamespace:
        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        pk: Any = input_data.get("pk", Undefined)
        if pk is Undefined:
            raise GraphQLMissingLookupFieldError(model=self.model, key="pk")

        counter = info.context.undine_internal.mutation_counter
        add_mutated_instances(counter, 1)

        instance = get_instance_or_raise(model=self.model, pk=input_data["pk"])

        pre_mutation(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            instance.delete()

        self.mutation_type.__after__(instance=instance, info=info, input_data=input_data)

        return SimpleNamespace(pk=pk)

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> SimpleNamespace:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: dict[str, Any] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        pk: Any = input_data.get("pk", Undefined)
        if pk is Undefined:
            raise GraphQLMissingLookupFieldError(model=self.model, key="pk")

        counter = info.context.undine_internal.mutation_counter
        add_mutated_instances(counter, 1)

        instance = await sync_to_async(get_instance_or_raise)(model=self.model, pk=input_data["pk"])

        await pre_mutation_async(
            instance=instance,
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            await instance.adelete()

        after_func = as_coroutine_func_if_not(self.mutation_type.__after__)
        await after_func(instance=instance, info=info, input_data=input_data)

        return SimpleNamespace(pk=pk)


# Bulk


@dataclasses.dataclass(frozen=True, slots=True)
class BulkCreateResolver[T: Model]:
    """Resolves a bulk create mutation for creating a list of model instances."""

    mutation_type: type[MutationType[T]]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[list[T]]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    @property
    def query_type(self) -> type[QueryType[T]]:
        return self.mutation_type.__query_type__()

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[T]:
        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        check_mutation_instance_limit(counter, len(input_data))

        instances: list[T] = [self.model() for _ in input_data]

        pre_mutation_many(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            instances = self.mutation_type.__bulk_mutate__(instances=instances, info=info, input_data=input_data)

        for instance, data in zip(instances, input_data, strict=True):
            self.mutation_type.__after__(instance=instance, info=info, input_data=data)

        resolver = QueryTypeManyResolver(
            query_type=self.query_type,
            entrypoint=self.entrypoint,
            additional_filter=Q(pk__in=[instance.pk for instance in instances]),
        )
        return resolver.run_sync(root, info)

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[T]:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        check_mutation_instance_limit(counter, len(input_data))

        instances: list[T] = [self.model() for _ in input_data]

        await pre_mutation_many_async(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        mutate_func = as_coroutine_func_if_not(self.mutation_type.__bulk_mutate__)

        with convert_integrity_errors():
            instances = await mutate_func(instances=instances, info=info, input_data=input_data)

        after_func = as_coroutine_func_if_not(self.mutation_type.__after__)

        for instance, data in zip(instances, input_data, strict=True):
            await after_func(instance=instance, info=info, input_data=data)

        resolver = QueryTypeManyResolver(
            query_type=self.query_type,
            entrypoint=self.entrypoint,
            additional_filter=Q(pk__in=[instance.pk for instance in instances]),
        )
        return await resolver.run_async(root, info)


@dataclasses.dataclass(frozen=True, slots=True)
class BulkUpdateResolver[T: Model]:
    """Resolves a bulk update mutation for updating a list of model instances."""

    mutation_type: type[MutationType[T]]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[list[T]]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    @property
    def query_type(self) -> type[QueryType[T]]:
        return self.mutation_type.__query_type__()

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[T]:
        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        check_mutation_instance_limit(counter, len(input_data))

        pks = get_pks_from_list_of_dicts(input_data)
        instances = get_instances_or_raise(model=self.model, pks=pks)
        instance_map = {instance.pk: instance for instance in instances}
        instances = [instance_map[pk] for pk in pks]

        pre_mutation_many(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            instances = self.mutation_type.__bulk_mutate__(instances=instances, info=info, input_data=input_data)

        for instance, data in zip(instances, input_data, strict=True):
            self.mutation_type.__after__(instance=instance, info=info, input_data=data)

        resolver = QueryTypeManyResolver(
            query_type=self.query_type,
            entrypoint=self.entrypoint,
            additional_filter=Q(pk__in=[instance.pk for instance in instances]),
        )
        return resolver.run_sync(root, info)

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[T]:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        check_mutation_instance_limit(counter, len(input_data))

        pks = get_pks_from_list_of_dicts(input_data)
        instances = await sync_to_async(get_instances_or_raise)(model=self.model, pks=pks)
        instance_map = {instance.pk: instance for instance in instances}
        instances = [instance_map[pk] for pk in pks]

        await pre_mutation_many_async(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        mutate_func = as_coroutine_func_if_not(self.mutation_type.__bulk_mutate__)

        with convert_integrity_errors():
            instances = await mutate_func(instances=instances, info=info, input_data=input_data)

        after_func = as_coroutine_func_if_not(self.mutation_type.__after__)

        for instance, data in zip(instances, input_data, strict=True):
            await after_func(instance=instance, info=info, input_data=data)

        resolver = QueryTypeManyResolver(
            query_type=self.query_type,
            entrypoint=self.entrypoint,
            additional_filter=Q(pk__in=[instance.pk for instance in instances]),
        )
        return await resolver.run_async(root, info)


@dataclasses.dataclass(frozen=True, slots=True)
class BulkDeleteResolver[T: Model]:
    """Resolves a bulk delete mutation for deleting a list of model instances."""

    mutation_type: type[MutationType]
    entrypoint: Entrypoint

    def __call__(self, root: Any, info: GQLInfo, **kwargs: Any) -> AwaitableOrValue[list[SimpleNamespace]]:
        if undine_settings.ASYNC:
            return self.run_async(root, info, **kwargs)
        return self.run_sync(root, info, **kwargs)

    @property
    def model(self) -> type[T]:
        return self.mutation_type.__model__  # type: ignore[return-value]

    def run_sync(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[SimpleNamespace]:
        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        add_mutated_instances(counter, len(input_data))

        pks = get_pks_from_list_of_dicts(input_data)
        instances = get_instances_or_raise(model=self.model, pks=pks)
        instance_map = {instance.pk: instance for instance in instances}
        instances = [instance_map[pk] for pk in pks]

        pre_mutation_many(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            get_default_manager(self.model).filter(pk__in=pks).delete()

        for instance, data in zip(instances, input_data, strict=True):
            self.mutation_type.__after__(instance=instance, info=info, input_data=data)

        return [SimpleNamespace(pk=pk) for pk in pks]

    async def run_async(self, root: Any, info: GQLInfo, **kwargs: Any) -> list[SimpleNamespace]:
        # Fetch user eagerly so that it's available in synchronous parts of the code.
        await pre_evaluate_request_user(info)

        input_data: list[dict[str, Any]] = kwargs[undine_settings.MUTATION_INPUT_DATA_KEY]

        counter = info.context.undine_internal.mutation_counter
        add_mutated_instances(counter, len(input_data))

        pks = get_pks_from_list_of_dicts(input_data)
        instances = await sync_to_async(get_instances_or_raise)(model=self.model, pks=pks)
        instance_map = {instance.pk: instance for instance in instances}
        instances = [instance_map[pk] for pk in pks]

        await pre_mutation_many_async(
            instances=instances,  # type: ignore[arg-type]
            info=info,
            input_data=input_data,
            mutation_type=self.mutation_type,
        )

        with convert_integrity_errors():
            await get_default_manager(self.model).filter(pk__in=pks).adelete()

        after_func = as_coroutine_func_if_not(self.mutation_type.__after__)

        for instance, data in zip(instances, input_data, strict=True):
            await after_func(instance=instance, info=info, input_data=data)

        return [SimpleNamespace(pk=pk) for pk in pks]
