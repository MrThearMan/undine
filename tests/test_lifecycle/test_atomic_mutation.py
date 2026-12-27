from __future__ import annotations

import contextlib

import pytest

from tests.helpers import make_hook_context
from undine.exceptions import GraphQLAsyncAtomicMutationNotSupportedError
from undine.lifecycle.atomic_mutation import AtomicMutationHook


@pytest.mark.django_db
def test_atomic_mutation_hook__no_error(undine_settings) -> None:

    context = make_hook_context(source="mutation @atomic { dummy }")
    hook = AtomicMutationHook(context=context)

    gen = hook.on_execution()
    next(gen)  # enters atomic transaction, yields

    # hook.error is None. Should call atomic.__exit__(None, None, None)
    with contextlib.suppress(StopIteration):
        next(gen)

    assert hook.error is None


@pytest.mark.django_db
def test_atomic_mutation_hook__exception_during_execution(undine_settings) -> None:

    context = make_hook_context(source="mutation @atomic { dummy }")
    hook = AtomicMutationHook(context=context)

    gen = hook.on_execution()
    next(gen)  # enters atomic transaction, yields

    with pytest.raises(ValueError, match="boom"):
        gen.throw(ValueError("boom"))  # triggers except BaseException → atomic.__exit__ → re-raise


@pytest.mark.django_db
def test_atomic_mutation_hook__resolver_error_captured(undine_settings) -> None:

    context = make_hook_context(source="mutation @atomic { dummy }")
    hook = AtomicMutationHook(context=context)

    gen = hook.on_execution()
    next(gen)  # enters atomic transaction, yields

    hook.error = ValueError("captured in resolver")  # simulate AtomicMutationHook.resolve capturing an error

    with contextlib.suppress(StopIteration):
        next(gen)  # completes normally → else branch → self.error is not None → atomic.__exit__ with error

    assert hook.error is None  # finally block clears it


@pytest.mark.django_db(transaction=True)
async def test_atomic_mutation_hook__async_raises(undine_settings) -> None:

    context = make_hook_context(source="mutation @atomic { dummy }")
    hook = AtomicMutationHook(context=context)

    gen = hook.on_execution_async()
    with pytest.raises(GraphQLAsyncAtomicMutationNotSupportedError):
        await anext(gen)
