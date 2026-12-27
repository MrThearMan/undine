from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from django.db import transaction  # noqa: ICN003

from undine.exceptions import GraphQLAsyncAtomicMutationNotSupportedError
from undine.gql.document import get_operation_definition, is_atomic_mutation
from undine.lifecycle.hooks import HookPriority, LifecycleHook
from undine.settings import undine_settings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

    from graphql import GraphQLFieldResolver

    from undine.lifecycle.hooks import LifecycleHookContext
    from undine.typing import GQLInfo


class AtomicMutationHook(LifecycleHook):
    """
    Hook for executing multiple GraphQL mutations atomically
    if the `@atomic` directive is used on a mutation.
    """

    priority: ClassVar[int] = HookPriority.ATOMIC_MUTATION

    @classmethod
    def is_enabled(cls) -> bool:
        return undine_settings.SCHEMA.mutation_type is not None

    def __init__(self, context: LifecycleHookContext) -> None:
        super().__init__(context)

        self.is_atomic_mutation: bool = False
        self.error: BaseException | None = None

    def on_execution(self) -> Generator[None, None, None]:
        operation_definition = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        self.is_atomic_mutation = is_atomic_mutation(operation_definition)

        if not self.is_atomic_mutation:
            yield
            return

        atomic = transaction.atomic()
        atomic.__enter__()  # noqa: PLC2801
        try:
            yield

        except BaseException as error:
            atomic.__exit__(error.__class__, error, error.__traceback__)
            raise

        else:
            if self.error is not None:
                atomic.__exit__(self.error.__class__, self.error, self.error.__traceback__)
            else:
                atomic.__exit__(None, None, None)

        finally:
            self.error = None

    async def on_execution_async(self) -> AsyncGenerator[None, None]:
        operation_definition = get_operation_definition(self.context.document, self.context.operation_name)  # type: ignore[arg-type]
        self.is_atomic_mutation = is_atomic_mutation(operation_definition)

        if not self.is_atomic_mutation:
            yield
            return

        # `transaction.atomic` is not supported in async contexts.
        raise GraphQLAsyncAtomicMutationNotSupportedError

    def resolve(self, func: GraphQLFieldResolver, root: Any, info: GQLInfo, **kwargs: Any) -> Any:  # type: ignore[override]
        try:
            return func(root, info, **kwargs)

        except BaseException as error:
            # If an exception is thrown in a top-level resolver, it's likely that the mutation did not complete
            # correctly (e.g. a permission or a validation error) and we should rollback the transaction.
            if self.is_atomic_mutation and len(info.path.as_list()) == 1:
                self.error = error
            raise
