from __future__ import annotations

import asyncio
import logging
import operator
from asyncio import Future, gather
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from graphql import ExecutionResult, GraphQLField, GraphQLInt, GraphQLObjectType, GraphQLSchema
from pytest_django import DjangoDbBlocker

from example_project.app.models import Task
from tests.factories import TaskFactory
from tests.helpers import (
    TEST_WAIT_TIME,
    MockRequest,
    RowLoaders,
    count_db_accesses,
    dataloader_state,
    dataloader_test_operation,
    exact,
)
from undine import DataLoader, Entrypoint, GQLInfo, QueryType, RootType, create_schema
from undine.core.text import dotpath
from undine.dataloaders import DataLoaderFuture
from undine.exceptions import (
    GraphQLDataLoaderOutsideOperationError,
    GraphQLDataLoaderPrimingError,
    GraphQLModelNotFoundError,
)
from undine.execution import execute_graphql_with_subscription
from undine.http.params import GraphQLHttpParams


@pytest.mark.django_db(transaction=True)
async def test_dataloader__success(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    resolves = 0
    loads = 0

    async def load_tasks(keys: list[int]) -> list[Task]:
        nonlocal loads
        loads += 1
        return [task async for task in Task.objects.filter(id__in=keys)]

    loader = DataLoader(load_fn=load_tasks)

    class Query(RootType):
        task = Entrypoint(TaskType)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            nonlocal resolves
            resolves += 1
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pkOne: Int!, $pkTwo: Int!) {
            taskOne: task(pk: $pkOne) {
                name
            }
            taskTwo: task(pk: $pkTwo) {
                name
            }
        }
    """

    task_one = await sync_to_async(TaskFactory.create)(name="Task 1")
    task_two = await sync_to_async(TaskFactory.create)(name="Task 2")

    result = await graphql_async(query, variables={"pkOne": task_one.pk, "pkTwo": task_two.pk})

    assert result.has_errors is False, result.errors

    assert result.data == {
        "taskOne": {"name": "Task 1"},
        "taskTwo": {"name": "Task 2"},
    }

    # The task resolver was called twice, but dataloader executed only once
    assert resolves == 2
    assert loads == 1


@pytest.mark.django_db(transaction=True)
async def test_dataloader__errors(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    async def load_tasks(keys: list[int]) -> list[Task]:  # noqa: RUF029
        return [task_one, GraphQLModelNotFoundError(model=Task, pk=task_two.pk)]

    loader = DataLoader(load_fn=load_tasks)

    class Query(RootType):
        task = Entrypoint(TaskType, nullable=True)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pkOne: Int!, $pkTwo: Int!) {
            taskOne: task(pk: $pkOne) {
                name
            }
            taskTwo: task(pk: $pkTwo) {
                name
            }
        }
    """

    task_one = await sync_to_async(TaskFactory.create)(name="Task 1")
    task_two = await sync_to_async(TaskFactory.create)(name="Task 2")

    result = await graphql_async(query, variables={"pkOne": task_one.pk, "pkTwo": task_two.pk})

    assert result.errors == [
        {
            "message": f"Primary key {task_two.pk} on model '{dotpath(Task)}' did not match any row.",
            "path": ["taskTwo"],
            "extensions": {
                "error_code": "MODEL_INSTANCE_NOT_FOUND",
                "status_code": 404,
            },
        }
    ]

    assert result.data == {
        "taskOne": {"name": "Task 1"},
        "taskTwo": None,
    }


@pytest.mark.django_db(transaction=True)
async def test_dataloader__loader_error__did_not_return_sorted_sequence(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    async def load_tasks(keys: list[int]) -> set[Task]:
        instances = [task async for task in Task.objects.filter(id__in=keys)]
        return set(instances)

    loader = DataLoader(load_fn=load_tasks)

    class Query(RootType):
        task = Entrypoint(TaskType, nullable=True)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pkOne: Int!, $pkTwo: Int!) {
            taskOne: task(pk: $pkOne) {
                name
            }
            taskTwo: task(pk: $pkTwo) {
                name
            }
        }
    """

    task_one = await sync_to_async(TaskFactory.create)(name="Task 1")
    task_two = await sync_to_async(TaskFactory.create)(name="Task 2")

    result = await graphql_async(query, variables={"pkOne": task_one.pk, "pkTwo": task_two.pk})

    assert result.errors == [
        {
            "message": "DataLoader returned wrong type of object, got 'set' but expected 'list' or 'tuple'",
            "path": ["taskOne"],
            "extensions": {
                "error_code": "DATA_LOADER_DID_NOT_RETURN_SORTED_SEQUENCE",
                "status_code": 500,
            },
        },
        {
            "message": "DataLoader returned wrong type of object, got 'set' but expected 'list' or 'tuple'",
            "path": ["taskTwo"],
            "extensions": {
                "error_code": "DATA_LOADER_DID_NOT_RETURN_SORTED_SEQUENCE",
                "status_code": 500,
            },
        },
    ]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__loader_error__returned_wrong_length(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    async def load_tasks(keys: list[int]) -> list[Task]:
        instances = [task async for task in Task.objects.filter(id__in=keys)]
        instances.append(task_two)
        return instances

    loader = DataLoader(load_fn=load_tasks)

    class Query(RootType):
        task = Entrypoint(TaskType, nullable=True)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pkOne: Int!, $pkTwo: Int!) {
            taskOne: task(pk: $pkOne) {
                name
            }
            taskTwo: task(pk: $pkTwo) {
                name
            }
        }
    """

    task_one = await sync_to_async(TaskFactory.create)(name="Task 1")
    task_two = await sync_to_async(TaskFactory.create)(name="Task 2")

    result = await graphql_async(query, variables={"pkOne": task_one.pk, "pkTwo": task_two.pk})

    assert result.errors == [
        {
            "message": "Wrong number of values returned from a DataLoader, got 3 but expected 2",
            "path": ["taskOne"],
            "extensions": {
                "error_code": "DATA_LOADER_WRONG_NUMBER_OF_VALUES_RETURNED",
                "status_code": 500,
            },
        },
        {
            "message": "Wrong number of values returned from a DataLoader, got 3 but expected 2",
            "path": ["taskTwo"],
            "extensions": {
                "error_code": "DATA_LOADER_WRONG_NUMBER_OF_VALUES_RETURNED",
                "status_code": 500,
            },
        },
    ]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__multiple_batches(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    resolves = 0
    loads = 0

    async def load_tasks(keys: list[int]) -> list[Task]:
        nonlocal loads
        loads += 1
        return [task async for task in Task.objects.filter(id__in=keys)]

    loader = DataLoader(load_fn=load_tasks, max_batch_size=1)

    class Query(RootType):
        task = Entrypoint(TaskType)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            nonlocal resolves
            resolves += 1
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pkOne: Int!, $pkTwo: Int!) {
            taskOne: task(pk: $pkOne) {
                name
            }
            taskTwo: task(pk: $pkTwo) {
                name
            }
        }
    """

    task_one = await sync_to_async(TaskFactory.create)(name="Task 1")
    task_two = await sync_to_async(TaskFactory.create)(name="Task 2")

    result = await graphql_async(query, variables={"pkOne": task_one.pk, "pkTwo": task_two.pk})

    assert result.has_errors is False, result.errors

    assert result.data == {
        "taskOne": {"name": "Task 1"},
        "taskTwo": {"name": "Task 2"},
    }

    # The task resolver was called twice, and the dataloader too,
    # since we made the requests in two batches
    assert resolves == 2
    assert loads == 2


async def test_dataloader__max_batch_size__zero_means_no_limit() -> None:
    loaded: list[list[int]] = []

    async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
        loaded.append(keys)
        return keys

    loader = DataLoader(load_fn=load_fn, max_batch_size=0)

    with dataloader_test_operation():
        assert await loader.load_many([1, 2]) == [1, 2]

    assert loaded == [[1, 2]]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__reuse_loaded(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    loaded: list[int] = []

    async def load_tasks(keys: list[int]) -> list[Task]:
        loaded.extend(keys)
        return [task async for task in Task.objects.filter(id__in=keys)]

    loader = DataLoader(load_fn=load_tasks)

    class Query(RootType):
        task = Entrypoint(TaskType)

        @task.resolve
        def resolve_task(self, info: GQLInfo, pk: int) -> Future[Task]:
            return loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($pk: Int!) {
            taskOne: task(pk: $pk) {
                name
            }
            taskTwo: task(pk: $pk) {
                name
            }
        }
    """

    task_1 = await sync_to_async(TaskFactory.create)(name="Task 1")

    result = await graphql_async(query, variables={"pk": task_1.pk})

    assert result.has_errors is False, result.errors

    assert result.data == {
        "taskOne": {"name": "Task 1"},
        "taskTwo": {"name": "Task 1"},
    }

    assert loaded == [task_1.pk]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime_another_dataloader(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task]): ...

    loaded_by_name = False
    loaded_by_id = False

    async def load_tasks_by_name(keys: list[str]) -> list[Task]:
        nonlocal loaded_by_name, name_loader, pk_loader
        loaded_by_name = True
        tasks = [task async for task in Task.objects.filter(name__in=keys)]
        keys = [task.pk for task in tasks]
        pk_loader.prime_many(keys=keys, values=tasks, can_prime_pending_loads=True)
        return tasks

    async def load_tasks_by_id(keys: list[int]) -> list[Task]:
        nonlocal loaded_by_id, name_loader, pk_loader
        loaded_by_id = True
        tasks = [task async for task in Task.objects.filter(id__in=keys)]
        keys = [task.name for task in tasks]
        name_loader.prime_many(keys=keys, values=tasks, can_prime_pending_loads=True)
        return tasks

    lock = asyncio.Lock()
    name_loader = DataLoader(load_fn=load_tasks_by_name, lock=lock)
    pk_loader = DataLoader(load_fn=load_tasks_by_id, lock=lock)

    class Query(RootType):
        task_by_name = Entrypoint(TaskType)
        task_by_pk = Entrypoint(TaskType)

        @task_by_name.resolve
        def resolve_task_by_name(self, info: GQLInfo, name: str) -> Future[Task]:
            return name_loader.load(name)

        @task_by_pk.resolve
        def resolve_task_by_pk(self, info: GQLInfo, pk: int) -> Future[Task]:
            return pk_loader.load(pk)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query($name: String! $pk: Int!) {
            taskByName(name: $name) {
                pk
                name
            }
            taskByPk(pk: $pk) {
                pk
                name
            }
        }
    """

    task_1 = await sync_to_async(TaskFactory.create)(name="Task 1")

    result = await graphql_async(query, variables={"name": task_1.name, "pk": task_1.pk})

    assert result.has_errors is False, result.errors

    assert result.data == {
        "taskByName": {"pk": str(task_1.pk), "name": task_1.name},
        "taskByPk": {"pk": str(task_1.pk), "name": task_1.name},
    }

    # Only one of the loaders should have run, but not both.
    assert loaded_by_name ^ loaded_by_id


@pytest.mark.django_db(transaction=True)
async def test_dataloader__concurrent_operations__do_not_share_state(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    loaded: list[list[str]] = []
    both_loading = asyncio.Barrier(2)

    async def load_names(keys: list[str]) -> list[str]:
        loaded.append(keys)
        # Both operations must be in their load function at the same time.
        # This fails if the operations share reused loads, batches or the lock.
        async with asyncio.timeout(1):
            await both_loading.wait()
        return [key.upper() for key in keys]

    loader = DataLoader(load_fn=load_names, lock=asyncio.Lock())

    class Query(RootType):
        @Entrypoint
        def name(self, info: GQLInfo, key: str) -> Future[str]:
            return loader.load(key)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = 'query { name(key: "foo") }'

    result_1, result_2 = await gather(graphql_async(query), graphql_async(query))

    assert result_1.has_errors is False, result_1.errors
    assert result_2.has_errors is False, result_2.errors

    assert result_1.data == {"name": "FOO"}
    assert result_2.data == {"name": "FOO"}

    assert loaded == [["foo"], ["foo"]]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__finished_operation__does_not_clear_other_operation(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    loaded: list[list[str]] = []
    first_load_done = asyncio.Event()
    other_operation_done = asyncio.Event()

    async def load_names(keys: list[str]) -> list[str]:  # noqa: RUF029
        loaded.append(keys)
        return [key.upper() for key in keys]

    loader = DataLoader(load_fn=load_names)

    class Query(RootType):
        @Entrypoint
        async def slow(self, info: GQLInfo) -> str:
            first = await loader.load("foo")
            first_load_done.set()
            await other_operation_done.wait()
            second = await loader.load("foo")
            return f"{first}-{second}"

        @Entrypoint
        def fast(self, info: GQLInfo) -> Future[str]:
            return loader.load("bar")

    undine_settings.SCHEMA = create_schema(query=Query)

    async def run_other_operation() -> None:
        await first_load_done.wait()
        response = await graphql_async("query { fast }")
        assert response.data == {"fast": "BAR"}
        other_operation_done.set()

    result, _ = await gather(graphql_async("query { slow }"), run_other_operation())

    assert result.has_errors is False, result.errors
    assert result.data == {"slow": "FOO-FOO"}

    # The second load in the first operation was reused, even after the other operation finished.
    assert loaded == [["foo"], ["bar"]]


async def test_dataloader__subscription__new_state_for_each_event(undine_settings) -> None:
    loaded: list[list[int]] = []

    async def load_numbers(keys: list[int]) -> list[int]:  # noqa: RUF029
        loaded.append(keys)
        return [len(loaded)] * len(keys)

    loader = DataLoader(load_fn=load_numbers)

    async def events() -> AsyncGenerator[int, None]:
        for _ in range(2):
            yield await loader.load(1)

    async def subscribe(root: Any, info: GQLInfo) -> AsyncGenerator[int, None]:
        await loader.load(0)
        return events()

    def resolve(root: int, info: GQLInfo) -> Future[int]:
        return loader.load(1)

    undine_settings.SCHEMA = GraphQLSchema(
        query=GraphQLObjectType("Query", fields={"noop": GraphQLField(GraphQLInt)}),
        subscription=GraphQLObjectType(
            "Subscription",
            fields={"number": GraphQLField(GraphQLInt, subscribe=subscribe, resolve=resolve)},
        ),
    )

    params = GraphQLHttpParams(document="subscription { number }", variables={}, operation_name=None, extensions={})
    stream = await execute_graphql_with_subscription(params=params, request=MockRequest(method="WEBSOCKET"))

    assert isinstance(stream, AsyncIterator)
    results = [result async for result in stream]

    # The subscribe function and the event stream can use DataLoaders.
    # In one event, the load in the event stream is reused when the event is executed.
    # The same key is loaded again for the second event, since loads are not reused between events.
    assert results == [ExecutionResult(data={"number": 2}), ExecutionResult(data={"number": 3})]
    assert loaded == [[0], [1], [1]]


@pytest.mark.django_db(transaction=True)
async def test_dataloader__defer(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    async def load_names(keys: list[str]) -> list[str]:  # noqa: RUF029
        return [key.upper() for key in keys]

    loader = DataLoader(load_fn=load_names)

    class Query(RootType):
        @Entrypoint
        def name(self, info: GQLInfo, key: str) -> Future[str]:
            return loader.load(key)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
          first: name(key: "foo")
          ... @defer {
            second: name(key: "bar")
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert responses == [
        {"data": {"first": "FOO"}, "pending": [{"id": "0", "path": []}], "hasNext": True},
        {"incremental": [{"data": {"second": "BAR"}, "id": "0"}], "completed": [{"id": "0"}], "hasNext": False},
    ]


async def test_dataloader__outside_operation() -> None:  # noqa: RUF029
    async def load_numbers(keys: list[int]) -> list[int]:  # noqa: RUF029
        return keys

    loader = DataLoader(load_fn=load_numbers)

    msg = "DataLoader can only be used during a GraphQL operation executed by Undine."
    with pytest.raises(GraphQLDataLoaderOutsideOperationError, match=exact(msg)):
        loader.load(1)


async def test_dataloader__lock_group() -> None:
    running = 0
    max_running = 0

    async def load_fn(keys: list[int]) -> list[int]:
        nonlocal running, max_running
        running += 1
        max_running = max(max_running, running)
        await asyncio.sleep(TEST_WAIT_TIME)
        running -= 1
        return keys

    lock = asyncio.Lock()
    other_loader = DataLoader(load_fn=load_fn)
    loader_1 = DataLoader(load_fn=load_fn, lock=lock)
    loader_2 = DataLoader(load_fn=load_fn, lock=lock)

    # Load functions of DataLoaders in the same lock group run one at a time in one operation.
    # A DataLoader outside the lock group runs at the same time as them.
    with dataloader_test_operation():
        results = await gather(other_loader.load(0), loader_1.load(1), loader_2.load(2))

    assert results == [0, 1, 2]
    assert max_running == 2

    max_running = 0

    async def run_operation(key: int) -> int:
        with dataloader_test_operation():
            return await loader_1.load(key)

    # Different operations don't block each other.
    results = await gather(run_operation(1), run_operation(2))

    assert results == [1, 2]
    assert max_running == 2


async def test_dataloader__primes() -> None:
    rows = [{"pk": 1, "name": "foo"}, {"pk": 2, "name": "bar"}]
    loaders = RowLoaders.create(rows)
    pk_loader, name_loader, loaded = loaders.pk_loader, loaders.name_loader, loaders.loaded
    pk_loader.primes(name_loader, key_fn=operator.itemgetter("name"))

    with dataloader_test_operation():
        by_pk = pk_loader.load_many([1, 2, 3])
        # This load is still pending when the pk loader primes the name loader.
        pending = name_loader.load("foo")

        # The error for the missing pk is not primed. If it was, `key_fn` would fail for it.
        results = await by_pk
        assert results[:2] == rows
        assert isinstance(results[2], ValueError)

        assert await pending == rows[0]
        assert await name_loader.load("bar") == rows[1]

    assert loaded == {"pk": [[1, 2, 3]], "name": []}

    # Another operation does not get the primed loads.
    with dataloader_test_operation():
        assert await name_loader.load("foo") == rows[0]

    assert loaded == {"pk": [[1, 2, 3]], "name": [["foo"]]}


async def test_dataloader__primes__each_other() -> None:
    rows = [{"pk": 1, "name": "foo"}, {"pk": 2, "name": "bar"}]
    loaders = RowLoaders.create(rows)
    pk_loader, name_loader, loaded = loaders.pk_loader, loaders.name_loader, loaders.loaded
    pk_loader.primes(name_loader, key_fn=operator.itemgetter("name"))
    name_loader.primes(pk_loader, key_fn=operator.itemgetter("pk"))

    with dataloader_test_operation():
        results = await gather(pk_loader.load(1), name_loader.load("bar"))
        assert results == rows

        # Both loaders were primed by the other one.
        results = await gather(pk_loader.load(2), name_loader.load("foo"))
        assert results == [rows[1], rows[0]]

    assert loaded == {"pk": [[1]], "name": [["bar"]]}


async def test_dataloader__primes__many_links() -> None:
    rows = [{"pk": 1, "name": "foo"}, {"pk": 2, "name": "bar"}]
    loaders = RowLoaders.create(rows)
    pk_loader, name_loader, loaded = loaders.pk_loader, loaders.name_loader, loaders.loaded
    other_loaders = RowLoaders.create(rows)
    other_name_loader, other_loaded = other_loaders.name_loader, other_loaders.loaded
    pk_loader.primes(name_loader, key_fn=operator.itemgetter("name"))
    pk_loader.primes(other_name_loader, key_fn=operator.itemgetter("name"))

    with dataloader_test_operation():
        assert await pk_loader.load(1) == rows[0]
        assert await name_loader.load("foo") == rows[0]
        assert await other_name_loader.load("foo") == rows[0]

    assert loaded == {"pk": [[1]], "name": []}
    assert other_loaded == {"pk": [], "name": []}


async def test_dataloader__primes__key_fn_error(caplog) -> None:
    rows = [{"pk": 1, "name": "foo"}]
    loaders = RowLoaders.create(rows)
    pk_loader, name_loader, loaded = loaders.pk_loader, loaders.name_loader, loaders.loaded
    pk_loader.primes(name_loader, key_fn=operator.itemgetter("missing"))

    with dataloader_test_operation():
        # An error in `key_fn` is logged, and does not fail the loads of the priming DataLoader.
        with caplog.at_level(logging.ERROR, logger="undine"):
            assert await pk_loader.load(1) == rows[0]

        # The other DataLoader was not primed, so it loads the value itself.
        assert await name_loader.load("foo") == rows[0]

    assert loaded == {"pk": [[1]], "name": [["foo"]]}
    assert [record.getMessage() for record in caplog.records] == ["Priming another DataLoader failed."]
    assert isinstance(caplog.records[0].exc_info[1], KeyError)


@pytest.mark.django_db(transaction=True)
async def test_dataloader__cancelled__task_group(django_db_blocker: DjangoDbBlocker) -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        async def load_task(task_id: int) -> Task:
            return await loader.load(task_id)

        async def load_project(project_id: int) -> None:  # noqa: RUF029
            msg = "Project not found"
            raise ValueError(msg)

        with count_db_accesses(django_db_blocker) as log:
            with pytest.raises(ExceptionGroup):  # noqa: PT012
                async with asyncio.TaskGroup() as group:
                    task_1 = group.create_task(load_project(1))
                    task_2 = group.create_task(load_task(ts.pk))

            # Wait for all tasks to complete
            await asyncio.sleep(TEST_WAIT_TIME)

        # Task 1 was no cancelled, but resulted in an exception.
        assert task_1.done() is True
        assert task_1.cancelled() is False
        assert task_1.exception() is not None

        # Task 2 was cancelled by task group.
        assert task_2.cancelled() is True

        # No database accesses since the task group cancelled all other tasks.
        assert log.count == 0


@pytest.mark.django_db(transaction=True)
async def test_dataloader__cancelled__gather(django_db_blocker: DjangoDbBlocker) -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        async def load_task(task_id: int) -> Task:
            return await loader.load(task_id)

        msg = "Project not found"

        async def load_project(project_id: int) -> None:  # noqa: RUF029
            raise ValueError(msg)

        task_1 = asyncio.create_task(load_project(1))
        task_2 = asyncio.create_task(load_task(ts.pk))

        with count_db_accesses(django_db_blocker) as log:
            with pytest.raises(ValueError, match=msg):
                await gather(task_1, task_2)

            # Wait for all tasks to complete
            await asyncio.sleep(TEST_WAIT_TIME)

        # Task 1 was no cancelled, but resulted in an exception.
        assert task_1.done() is True
        assert task_1.cancelled() is False
        assert task_1.exception() is not None

        # Task 2 executed and finished.
        assert task_2.done() is True
        assert task_2.cancelled() is False
        assert task_2.result() == ts

        # One access in the dataloader since no cancellation from gather.
        assert log.count == 1


@pytest.mark.django_db(transaction=True)
async def test_dataloader__load() -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        future = loader.load(ts.pk)

        assert future.done() is False

        result = await future
        assert result == ts

        assert future.done() is True
        assert future.result() == ts

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)

        future_2 = loader_2.load(ts.pk)
        assert ts.pk not in dataloader_state(loader_2).reusable_loads

        future_2.cancel()


@pytest.mark.django_db(transaction=True)
async def test_dataloader__load_many() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        future = loader.load_many([ts_1.pk, ts_2.pk])

        assert future.done() is False

        results = await future

        assert future.done() is True

        assert len(results) == 2
        assert results[0] == ts_1
        assert results[1] == ts_2

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)

        future_2 = loader_2.load_many(keys=[ts_1.pk, ts_2.pk])
        assert ts_1.pk not in dataloader_state(loader_2).reusable_loads
        assert ts_2.pk not in dataloader_state(loader_2).reusable_loads

        future_2.cancel()


@pytest.mark.django_db(transaction=True)
async def test_dataloader__load_many__exception() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        error = ValueError("foo")

        async def load_tasks(keys: list[int]) -> list[Task]:  # noqa: RUF029
            return [ts_1, error]

        loader = DataLoader(load_fn=load_tasks)

        future = loader.load_many([ts_1.pk, ts_2.pk])

        assert future.done() is False

        results = await future

        assert future.done() is True

        assert len(results) == 2
        assert results[0] == ts_1
        assert results[1] == error


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime() -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        result = loader.prime(key=ts.pk, value=ts)
        assert result == loader

        assert ts.pk in dataloader_state(loader).reusable_loads

        future = loader.load(ts.pk)
        assert future == dataloader_state(loader).reusable_loads[ts.pk].future

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)

        loader_2.prime(key=ts.pk, value=ts)
        assert ts.pk not in dataloader_state(loader_2).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__clear_then_prime_also_updates_current_batch() -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        # Scheduled a load for the current batch
        future = loader.load(key=ts.pk)
        load = DataLoaderFuture(key=ts.pk, future=future)
        assert ts.pk in dataloader_state(loader).reusable_loads
        assert dataloader_state(loader).current_batch.loads == [load]
        assert load.future.done() is False

        # Clear the reusable load for the key, load still persists in the current batch
        loader.clear(key=ts.pk)
        assert ts.pk not in dataloader_state(loader).reusable_loads
        assert dataloader_state(loader).current_batch.loads == [load]
        assert load.future.done() is False

        # Prime a reusable load for the same key, load is now done and removed from the current batch
        loader.prime(key=ts.pk, value=ts)
        assert ts.pk in dataloader_state(loader).reusable_loads
        assert dataloader_state(loader).current_batch.loads == []
        assert load.future.done() is True
        assert load.future.result() == ts


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__key_exists__cannot_prime_pending() -> None:  # noqa: RUF029
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)
        loader.prime(key=1, value=10)
        loader.prime(key=1, value=20)

        future = dataloader_state(loader).reusable_loads[1].future
        assert future.done()
        assert future.result() == 10


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__pending_already_done() -> None:  # noqa: RUF029
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)
        loader.prime(key=1, value=10)
        loader.prime(key=1, value=20, can_prime_pending_loads=True)

        future = dataloader_state(loader).reusable_loads[1].future
        assert future.done()
        assert future.result() == 10


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__pending_exception() -> None:
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)

        # Schedule a load. Future is pending (not done)
        future = loader.load(key=1)
        assert not future.done()

        error = ValueError("primed error")
        loader.prime(key=1, value=error, can_prime_pending_loads=True)

        assert future.done()
        with pytest.raises(ValueError, match="primed error"):
            await future


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__new_load_exception() -> None:  # noqa: RUF029
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)

        error = ValueError("new load error")
        loader.prime(key=999, value=error)

        assert 999 in dataloader_state(loader).reusable_loads

        future = dataloader_state(loader).reusable_loads[999].future
        assert future.done()
        assert future.exception() is error


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__exception_value() -> None:
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)

        # Schedule load for key 2 (puts it in `current_batch.loads` with undone future)
        future = loader.load(key=2)
        assert not future.done()

        # Clear key 2 from `reusable_loads` so priming creates a new entry
        loader.clear(key=2)
        assert 2 not in dataloader_state(loader).reusable_loads

        # Prime key 2 with an exception
        error = ValueError("batch error")
        loader.prime(key=2, value=error)

        # The original pending future (from `loader.load(2)`) should now have the exception
        assert future.done()
        with pytest.raises(ValueError, match="batch error"):
            await future

        # Also consume the new future
        new_future = dataloader_state(loader).reusable_loads[2].future
        assert new_future.done()
        with pytest.raises(ValueError, match="batch error"):
            await new_future


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime__multiple_prime_calls() -> None:  # noqa: RUF029
    with dataloader_test_operation():

        async def load_fn(keys: list[int]) -> list[int]:  # noqa: RUF029
            return keys

        loader = DataLoader(load_fn=load_fn)

        loader.prime(key=3, value=30)
        loader.prime(key=5, value=50)

        assert 3 in dataloader_state(loader).reusable_loads
        assert 5 in dataloader_state(loader).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime_many() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        result = loader.prime_many(keys=[ts_1.pk, ts_2.pk], values=[ts_1, ts_2])
        assert result == loader

        assert ts_1.pk in dataloader_state(loader).reusable_loads
        assert ts_2.pk in dataloader_state(loader).reusable_loads

        future_1 = loader.load(ts_1.pk)
        assert future_1 == dataloader_state(loader).reusable_loads[ts_1.pk].future

        future_2 = loader.load(ts_2.pk)
        assert future_2 == dataloader_state(loader).reusable_loads[ts_2.pk].future

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)
        loader_2.prime_many(keys=[ts_1.pk, ts_2.pk], values=[ts_1, ts_2])
        assert ts_1.pk not in dataloader_state(loader_2).reusable_loads
        assert ts_2.pk not in dataloader_state(loader_2).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__prime_many__different_lengths() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        with pytest.raises(GraphQLDataLoaderPrimingError):
            loader.prime_many(keys=[ts_1.pk, ts_2.pk], values=[ts_1])

        with pytest.raises(GraphQLDataLoaderPrimingError):
            loader.prime_many(keys=[ts_1.pk], values=[ts_1, ts_2])


@pytest.mark.django_db(transaction=True)
async def test_dataloader__clear() -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        loader.prime(key=ts.pk, value=ts)
        assert ts.pk in dataloader_state(loader).reusable_loads

        result = loader.clear(key=ts.pk)
        assert result == loader

        assert ts.pk not in dataloader_state(loader).reusable_loads

        # Clearing missing key should not raise an error
        loader.clear(key=ts.pk)

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)
        dataloader_state(loader_2).reusable_loads[ts.pk] = DataLoaderFuture(
            key=ts.pk, future=asyncio.get_running_loop().create_future()
        )
        loader_2.clear(key=ts.pk)

        assert ts.pk in dataloader_state(loader_2).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__clear_many() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        loader.prime_many(keys=[ts_1.pk, ts_2.pk], values=[ts_1, ts_2])

        assert ts_1.pk in dataloader_state(loader).reusable_loads
        assert ts_2.pk in dataloader_state(loader).reusable_loads

        result = loader.clear_many(keys=[ts_1.pk, ts_2.pk])
        assert result == loader

        assert ts_1.pk not in dataloader_state(loader).reusable_loads
        assert ts_2.pk not in dataloader_state(loader).reusable_loads

        # Clearing missing key should not raise an error
        loader.clear_many(keys=[ts_1.pk, ts_2.pk])

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)
        dataloader_state(loader_2).reusable_loads[ts_1.pk] = DataLoaderFuture(
            key=ts_1.pk, future=asyncio.get_running_loop().create_future()
        )
        dataloader_state(loader_2).reusable_loads[ts_2.pk] = DataLoaderFuture(
            key=ts_2.pk, future=asyncio.get_running_loop().create_future()
        )
        loader_2.clear_many(keys=[ts_1.pk, ts_2.pk])

        assert ts_1.pk in dataloader_state(loader_2).reusable_loads
        assert ts_2.pk in dataloader_state(loader_2).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__clear_all() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        async def load_tasks(keys: list[int]) -> list[Task]:
            return [task async for task in Task.objects.filter(id__in=keys)]

        loader = DataLoader(load_fn=load_tasks)

        loader.prime_many(keys=[ts_1.pk, ts_2.pk], values=[ts_1, ts_2])

        assert ts_1.pk in dataloader_state(loader).reusable_loads
        assert ts_2.pk in dataloader_state(loader).reusable_loads

        result = loader.clear_all()
        assert result == loader

        assert ts_1.pk not in dataloader_state(loader).reusable_loads
        assert ts_2.pk not in dataloader_state(loader).reusable_loads

        loader_2 = DataLoader(load_fn=load_tasks, reuse_loads=False)
        dataloader_state(loader_2).reusable_loads[ts_1.pk] = DataLoaderFuture(
            key=ts_1.pk, future=asyncio.get_running_loop().create_future()
        )
        dataloader_state(loader_2).reusable_loads[ts_2.pk] = DataLoaderFuture(
            key=ts_2.pk, future=asyncio.get_running_loop().create_future()
        )
        loader_2.clear_all()

        assert ts_1.pk in dataloader_state(loader_2).reusable_loads
        assert ts_2.pk in dataloader_state(loader_2).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__key_hash_fn() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 1")

        async def load_tasks(keys: list[Task]) -> list[Task]:  # noqa: RUF029
            return keys

        def key_hash_fn(key: Task) -> int:
            return key.pk

        loader = DataLoader(load_fn=load_tasks, key_hash_fn=key_hash_fn)

        future = loader.load(ts_1)

        assert ts_1.pk in dataloader_state(loader).reusable_loads

        result = await future
        assert result == ts_1

        loader.prime(key=ts_2, value=ts_2)

        assert ts_2.pk in dataloader_state(loader).reusable_loads

        loader.clear(key=ts_2)

        assert ts_2.pk not in dataloader_state(loader).reusable_loads

        loader.clear_many([ts_1, ts_2])

        assert ts_1.pk not in dataloader_state(loader).reusable_loads
        assert ts_2.pk not in dataloader_state(loader).reusable_loads


@pytest.mark.django_db(transaction=True)
async def test_dataloader__future_cancelled_during_load_fn() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        future_to_cancel: asyncio.Future | None = None

        async def load_tasks(keys: list[int]) -> list[Task]:  # noqa: RUF029
            if future_to_cancel is not None:
                future_to_cancel.cancel()
            return [ts_1, ts_2]

        loader = DataLoader(load_fn=load_tasks)

        f1 = loader.load(ts_1.pk)
        future_to_cancel = f1
        f2 = loader.load(ts_2.pk)

        await asyncio.sleep(TEST_WAIT_TIME)

        assert f1.cancelled()
        assert not f2.cancelled()
        assert f2.result() == ts_2


@pytest.mark.django_db(transaction=True)
async def test_dataloader__future_cancelled_before_exception_handling() -> None:
    with dataloader_test_operation():
        ts_1 = await sync_to_async(TaskFactory.create)(name="Task 1")
        ts_2 = await sync_to_async(TaskFactory.create)(name="Task 2")

        future_to_cancel: asyncio.Future | None = None
        load_error = ValueError("Load failed")

        async def load_tasks(keys: list[int]) -> list[Task]:  # noqa: RUF029
            if future_to_cancel is not None:
                future_to_cancel.cancel()
            raise load_error

        loader = DataLoader(load_fn=load_tasks)

        f1 = loader.load(ts_1.pk)
        future_to_cancel = f1
        f2 = loader.load(ts_2.pk)

        await asyncio.sleep(TEST_WAIT_TIME)

        assert f1.cancelled()
        assert not f2.cancelled()
        assert f2.exception() is load_error


@pytest.mark.django_db(transaction=True)
async def test_dataloader__load_function_task_cancelled_when_all_futures_done(django_db_blocker) -> None:
    with dataloader_test_operation():
        ts = await sync_to_async(TaskFactory.create)(name="Task 1")

        load_fn_started = asyncio.Event()

        async def load_tasks(keys: list[int]) -> list[Task]:
            load_fn_started.set()
            await asyncio.sleep(10.0)
            return []

        loader = DataLoader(load_fn=load_tasks)
        future = loader.load(ts.pk)

        await load_fn_started.wait()
        future.cancel()

        with count_db_accesses(django_db_blocker) as log:
            await asyncio.sleep(TEST_WAIT_TIME)

        assert future.cancelled()
        assert log.count == 0
