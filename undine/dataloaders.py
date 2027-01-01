from __future__ import annotations

import asyncio
import dataclasses
from asyncio import gather, get_running_loop
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Self

from undine.core.logging import logger
from undine.exceptions import (
    GraphQLDataLoaderDidNotReturnSortedSequenceError,
    GraphQLDataLoaderOutsideOperationError,
    GraphQLDataLoaderPrimingError,
    GraphQLDataLoaderWrongNumberOfValuesReturnedError,
)

if TYPE_CHECKING:
    from asyncio import Future
    from collections.abc import Callable, Coroutine, Generator, Hashable, Iterable

    from undine.typing import GQLContext, SortedSequence, SortedSequenceWithErrors

__all__ = [
    "DataLoader",
]


@contextmanager
def dataloader_operation(context: GQLContext) -> Generator[None, None, None]:
    """
    Make DataLoaders use the state of the GraphQL operation with the given context.
    Tasks created inside this block copy the context, so they also use the same state.
    """
    token = _operation_context.set(context)
    try:
        yield
    finally:
        _operation_context.reset(token)


def reset_dataloader_states(context: GQLContext) -> None:
    context.undine_internal.dataloader_states.clear()


class DataLoader[TKey, TResult]:
    """A utility for loading data in batches. Requires an async server."""

    def __init__(
        self,
        *,
        load_fn: Callable[[list[TKey]], Coroutine[None, None, SortedSequenceWithErrors[TResult]]],
        max_batch_size: int | None = None,
        reuse_loads: bool = True,
        key_hash_fn: Callable[[TKey], Hashable] = lambda x: x,
        lock: asyncio.Lock | None = None,
    ) -> None:
        """
        Create a new DataLoader.

        :param load_fn: Coroutine function used to load the data for the given keys.
        :param max_batch_size: Maximum number of keys to load in a single batch.
                                If `None`, all keys will be loaded in a single batch.
        :param reuse_loads: Whether loads should be reused for the same load key.
        :param key_hash_fn: Function used to generate a hash from a load key.
                            Loads with the same hash will be reused if `reuse_loads` is `True`.
                            Required if load key is not hashable.
        :param lock: A lock that groups DataLoaders that can load the same object from different keys.
                     In each GraphQL operation, the load functions of the DataLoaders in a group
                     run one at a time, so they don't fetch the same object twice.
        """
        self.load_fn = load_fn
        self.max_batch_size = max_batch_size
        self.reuse_loads = reuse_loads
        self.key_hash_fn = key_hash_fn
        self.lock_group = lock
        self.priming_links: list[DataLoaderPrimingLink[TResult, Any]] = []

    def primes[TOtherKey](
        self,
        other_loader: DataLoader[TOtherKey, TResult],
        *,
        key_fn: Callable[[TResult], TOtherKey],
    ) -> Self:
        """
        Prime the other DataLoader with the values loaded by this DataLoader.
        Pending loads of the other DataLoader are also primed. Errors are not primed.

        :param other_loader: The DataLoader to prime.
        :param key_fn: Function that returns the key in the other DataLoader for a loaded value.
        """
        link = DataLoaderPrimingLink(loader=other_loader, key_fn=key_fn)
        self.priming_links.append(link)
        return self

    def load(self, key: TKey) -> Future[TResult]:
        """Schedule a load for the given key."""
        state = self._get_state()

        if self.reuse_loads:
            load = state.reusable_loads.get(self.key_hash_fn(key))
            if load is not None and not load.future.cancelled():
                return load.future

        batch = self._get_open_batch(state)
        load = _create_load(key)

        batch.loads.append(load)
        if self.reuse_loads:
            state.reusable_loads[self.key_hash_fn(key)] = load

        return load.future

    def load_many(self, keys: Iterable[TKey]) -> Future[list[TResult | BaseException]]:
        """Schedule loads for the given keys."""
        return gather(*map(self.load, keys), return_exceptions=True)

    def clear(self, key: TKey) -> Self:
        """Remove a load by the given key from the reusable loads."""
        return self.clear_many(keys=[key])

    def clear_many(self, keys: Iterable[TKey]) -> Self:
        """Remove loads by the given keys from the reusable loads."""
        state = self._get_state()
        if self.reuse_loads:
            for key in keys:
                state.reusable_loads.pop(self.key_hash_fn(key), None)
        return self

    def clear_all(self) -> Self:
        """Remove all loads from the reusable loads."""
        state = self._get_state()
        if self.reuse_loads:
            state.reusable_loads.clear()
        return self

    def prime(
        self,
        key: TKey,
        value: TResult | BaseException,
        *,
        can_prime_pending_loads: bool = False,
    ) -> Self:
        """
        Add a value to reusable loads for the given key.

        :param key: The key to prime.
        :param value: The value to prime.
        :param can_prime_pending_loads: If `True`, pending loads for the key can also be primed.
        """
        return self.prime_many(keys=[key], values=[value], can_prime_pending_loads=can_prime_pending_loads)

    def prime_many(
        self,
        keys: SortedSequence[TKey],
        values: SortedSequenceWithErrors[TResult],
        *,
        can_prime_pending_loads: bool = False,
    ) -> Self:
        """
        Add values to reusable loads for the given keys.
        A key in the keys sequence should match the value at the same index in the values sequence.

        :param keys: The keys to prime.
        :param values: The values to prime.
        :param can_prime_pending_loads: If `True`, pending loads for the key can also be primed.
        """
        state = self._get_state()
        if not self.reuse_loads:
            return self

        if len(keys) != len(values):
            raise GraphQLDataLoaderPrimingError(keys=len(keys), values=len(values))

        loads_changed = False

        for key, value in zip(keys, values, strict=False):
            key_hash = self.key_hash_fn(key)
            if key_hash in state.reusable_loads:
                if can_prime_pending_loads:
                    load = state.reusable_loads[key_hash]
                    if not load.future.done():
                        # Some loads in the current batch might now be completed and can be removed from it.
                        loads_changed = True
                        _set_future(load.future, value)

                continue

            # There might be loads for the same keys in the current batch
            # if a load was first cleared and then primed again.
            loads_changed = True
            load = _create_load(key)
            state.reusable_loads[key_hash] = load
            _set_future(load.future, value)

        if loads_changed:
            self._prime_batch(state, keys=keys, values=values)

        return self

    def _get_state(self) -> DataLoaderState[TKey, TResult]:
        context = _operation_context.get(None)
        if context is None:
            raise GraphQLDataLoaderOutsideOperationError

        states = context.undine_internal.dataloader_states
        state = states.get(self)
        if state is None:
            lock = self._get_operation_lock(states)
            state = DataLoaderState(lock=lock)
            states[self] = state

        return state

    def _get_operation_lock(self, states: dict[DataLoader[Any, Any], DataLoaderState[Any, Any]]) -> asyncio.Lock:
        if self.lock_group is not None:
            for loader, state in states.items():
                if loader.lock_group is self.lock_group:
                    return state.lock
        return asyncio.Lock()

    def _get_open_batch(self, state: DataLoaderState[TKey, TResult]) -> DataLoaderBatch[TKey, TResult]:
        batch = state.current_batch
        if batch is None or batch.dispatched or self._is_full(batch):
            batch = DataLoaderBatch(loader=self, lock=state.lock)
            state.current_batch = batch
        return batch

    def _is_full(self, batch: DataLoaderBatch[TKey, TResult]) -> bool:
        # Zero means no limit, same as `None`.
        if not self.max_batch_size:
            return False
        return len(batch.loads) >= self.max_batch_size

    def _prime_batch(
        self,
        state: DataLoaderState[TKey, TResult],
        *,
        keys: SortedSequence[TKey],
        values: SortedSequenceWithErrors[TResult],
    ) -> None:
        """Set values for loads in the current batch for the given keys."""
        current_batch = state.current_batch
        if current_batch is None or current_batch.dispatched:
            return

        batch_updated = False

        for load in current_batch.loads:
            if load.future.done():
                continue

            if load.key in keys:  # pragma: no branch
                batch_updated = True
                value = values[keys.index(load.key)]
                _set_future(load.future, value)

        if batch_updated:
            current_batch.loads[:] = [load for load in current_batch.loads if not load.future.done()]


@dataclasses.dataclass(slots=True, kw_only=True)
class DataLoaderState[TKey, TResult]:
    """State of a DataLoader in one GraphQL operation."""

    lock: asyncio.Lock
    """Lock that synchronizes the load functions of the DataLoaders in the same lock group."""

    reusable_loads: dict[Hashable, DataLoaderFuture[TKey, TResult]] = dataclasses.field(default_factory=dict)
    """Loads that have been scheduled or completed and can be reused for the given key."""

    current_batch: DataLoaderBatch[TKey, TResult] | None = None
    """Current batch of loads."""


@dataclasses.dataclass(slots=True, frozen=True, kw_only=True)
class DataLoaderPrimingLink[TResult, TOtherKey]:
    """A link from a DataLoader to another DataLoader that is primed with its loaded values."""

    loader: DataLoader[TOtherKey, TResult]
    """The DataLoader to prime."""

    key_fn: Callable[[TResult], TOtherKey]
    """Function that returns the key in the other DataLoader for a loaded value."""

    def prime(self, values: SortedSequenceWithErrors[TResult]) -> None:
        loaded_values = [value for value in values if not isinstance(value, BaseException)]
        keys = [self.key_fn(value) for value in loaded_values]
        self.loader.prime_many(keys=keys, values=loaded_values, can_prime_pending_loads=True)


@dataclasses.dataclass(slots=True, kw_only=True)
class DataLoaderBatch[TKey, TResult]:
    """A batch of loads to be loaded for a DataLoader."""

    loader: DataLoader[TKey, TResult]
    """The DataLoader this batch belongs to."""

    lock: asyncio.Lock
    """Lock of the DataLoader's lock group in the GraphQL operation this batch belongs to."""

    loads: list[DataLoaderFuture[TKey, TResult]] = dataclasses.field(default_factory=list)
    """Loads that have been scheduled in this batch."""

    dispatched: bool = False
    """Whether the batch has started loading data or not."""

    def __post_init__(self) -> None:
        # Schedule the batch to be dispatched after all resolvers in the operation have been executed.
        # This also retains the reference to the batch if a new batch is created.
        dispatch = self.dispatch()
        get_running_loop().create_task(dispatch)

    async def dispatch(self) -> None:
        """Execute the load function and set the results for the loads in the batch."""
        async with self.lock:
            self.dispatched = True

            self.loads[:] = [load for load in self.loads if not load.future.done()]
            if not self.loads:
                return

            keys = [load.key for load in self.loads]

            try:
                values = await self.load(keys)

                if not isinstance(values, list | tuple):
                    raise GraphQLDataLoaderDidNotReturnSortedSequenceError(got=type(values))  # noqa: TRY301

                if len(values) != len(keys):
                    raise GraphQLDataLoaderWrongNumberOfValuesReturnedError(got=len(values), expected=len(keys))  # noqa: TRY301

            except Exception as error:  # noqa: BLE001
                for load in self.loads:
                    if not load.future.done():
                        load.future.set_exception(error)
                return

            for load, value in zip(self.loads, values, strict=True):
                if not load.future.done():
                    _set_future(load.future, value)

            # Priming is an optimization, so its errors should not fail the loads of this batch.
            for link in self.loader.priming_links:
                try:
                    link.prime(values)
                except Exception:  # noqa: BLE001
                    logger.exception("Priming another DataLoader failed.")

    def load(self, keys: list[TKey]) -> asyncio.Task[SortedSequenceWithErrors[TResult]]:
        """Schedule the load function to run with the given keys."""
        load_function = self.loader.load_fn(keys)
        load_function_task = get_running_loop().create_task(load_function)

        # Cancel the load function task in case a future expecting results from it is canceled
        # and all other futures are done while the load is still running. This can happen, for example,
        # when a TaskGroup is canceled due to an exception in one of its tasks. Otherwise,
        # the load function might use resources that are no longer available, e.g. a database connection.
        def callback(future: Future[TResult]) -> None:
            if future.cancelled() and all(load_.future.done() for load_ in self.loads):
                load_function_task.cancel()

        for load in self.loads:
            if not load.future.done():  # pragma: no branch
                load.future.add_done_callback(callback)

        return load_function_task


@dataclasses.dataclass(slots=True, frozen=True, kw_only=True)
class DataLoaderFuture[TKey, TResult]:
    """A Future in a DataLoaderBatch where the data is loaded."""

    key: TKey
    """The load key for this load."""

    future: Future[TResult]
    """The future that will be set when the load is completed."""


_operation_context: ContextVar[GQLContext] = ContextVar("undine_dataloader_operation_context")


def _set_future[TResult](future: Future[TResult], value: TResult | BaseException) -> None:
    if isinstance(value, BaseException):
        future.set_exception(value)
    else:
        future.set_result(value)


def _create_load[TKey, TResult](key: TKey) -> DataLoaderFuture[TKey, TResult]:
    future: Future[TResult] = get_running_loop().create_future()
    return DataLoaderFuture(key=key, future=future)
