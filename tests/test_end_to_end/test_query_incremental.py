from __future__ import annotations

import asyncio
import operator
from typing import AsyncIterator

import pytest
from asgiref.sync import sync_to_async
from graphql import GraphQLError, InitialIncrementalExecutionResult, SubsequentIncrementalExecutionResult

from example_project.app.models import Task
from tests.factories import TaskFactory
from undine import Entrypoint, Field, GQLInfo, QueryType, RootType, create_schema
from undine.exceptions import GraphQLPermissionError
from undine.optimizer import OptimizationData
from undine.transport.incremental import IncrementalDeliveryResponse

pytestmark = [
    pytest.mark.django_db(transaction=True),
]


# Defer directive


async def test_end_to_end__defer(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    responses = [response async for response in graphql_async.incremental_delivery(query)]

    assert len(responses) == 2

    # The response payload is kept as a dataclass wrapping the graphql-core execution results.
    assert isinstance(responses[0].result, IncrementalDeliveryResponse)
    assert isinstance(responses[0].result.result, InitialIncrementalExecutionResult)
    assert isinstance(responses[1].result.result, SubsequentIncrementalExecutionResult)

    assert responses[0].json == {
        "hasNext": True,
        "data": {
            "tasks": [
                {"name": "foo"},
                {"name": "bar"},
                {"name": "baz"},
            ],
        },
        "pending": [
            {"id": "0", "path": ["tasks", 0]},
            {"id": "1", "path": ["tasks", 1]},
            {"id": "2", "path": ["tasks", 2]},
        ],
    }

    assert responses[1].json == {
        "hasNext": False,
        "incremental": [
            {"id": "0", "data": {"slow": "slow"}},
            {"id": "1", "data": {"slow": "slow"}},
            {"id": "2", "data": {"slow": "slow"}},
        ],
        "completed": [
            {"id": "0"},
            {"id": "1"},
            {"id": "2"},
        ],
    }


async def test_end_to_end__defer__multiple_subsequent_responses(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    # Each deferred field blocks on its own event so that the responses are released one at a time.
    # Spacing the fields apart with sleeps instead would batch them into one response on a slow machine.
    release = {1: asyncio.Event(), 2: asyncio.Event(), 3: asyncio.Event()}

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            await release[self.points].wait()
            return "slow"

        @slow.optimize
        def slow_optimized(self, data: OptimizationData, info: GQLInfo) -> None:
            return data.only_fields.add("points")

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)

    responses = [(await anext(stream)).json]

    for points in [1, 2, 3]:
        release[points].set()
        responses.append((await anext(stream)).json)

    with pytest.raises(StopAsyncIteration):
        await anext(stream)

    assert len(responses) == 4

    assert responses[0] == {
        "hasNext": True,
        "data": {
            "tasks": [
                {"name": "foo"},
                {"name": "bar"},
                {"name": "baz"},
            ],
        },
        "pending": [
            {"id": "0", "path": ["tasks", 0]},
            {"id": "1", "path": ["tasks", 1]},
            {"id": "2", "path": ["tasks", 2]},
        ],
    }

    assert responses[1] == {
        "hasNext": True,
        "completed": [{"id": "0"}],
        "incremental": [
            {"id": "0", "data": {"slow": "slow"}},
        ],
    }

    assert responses[2] == {
        "hasNext": True,
        "completed": [{"id": "1"}],
        "incremental": [
            {"id": "1", "data": {"slow": "slow"}},
        ],
    }

    assert responses[3] == {
        "hasNext": False,
        "completed": [{"id": "2"}],
        "incremental": [
            {"id": "2", "data": {"slow": "slow"}},
        ],
    }


async def test_end_to_end__defer__errors_in_initial_responses(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @name.permissions
        def name_permissions(self: Task, info: GQLInfo, value: str) -> None:
            raise GraphQLPermissionError

        @Field
        async def slow(self: Task) -> str:
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert len(responses) == 1

    assert responses[0] == {
        "data": None,
        "errors": [
            {
                "message": "Permission denied.",
                "path": ["tasks", 0, "name"],
                "extensions": {"error_code": "PERMISSION_DENIED", "status_code": 403},
            }
        ],
        "hasNext": False,
    }


async def test_end_to_end__defer__request_error(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
          tasks {
            ... @defer {
              unknown
            }
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert responses == [
        {
            "errors": [
                {
                    "message": "Cannot query field 'unknown' on type 'TaskType'.",
                    "extensions": {"status_code": 400},
                },
            ],
            "hasNext": False,
        },
    ]


async def test_end_to_end__defer__errors_in_initial_responses__nullable_field(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        def broken(self: Task) -> str | None:
            msg = "Broken."
            raise GraphQLError(msg)

        @Field
        async def slow(self: Task) -> str:
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)

    query = """
        query {
          tasks {
            name
            broken
            ... @defer {
              slow
            }
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert responses == [
        {
            "hasNext": True,
            "data": {
                "tasks": [
                    {"name": "foo", "broken": None},
                ],
            },
            "errors": [
                {
                    "message": "Broken.",
                    "path": ["tasks", 0, "broken"],
                    "extensions": {"status_code": 400},
                }
            ],
            "pending": [
                {"id": "0", "path": ["tasks", 0]},
            ],
        },
        {
            "hasNext": False,
            "incremental": [
                {"id": "0", "data": {"slow": "slow"}},
            ],
            "completed": [
                {"id": "0"},
            ],
        },
    ]


async def test_end_to_end__defer__errors_in_initial_responses__sync_root_fields(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class Query(RootType):
        @Entrypoint
        def example(self) -> str:
            return "foo"

        @Entrypoint
        def broken(self) -> str | None:
            msg = "Broken."
            raise GraphQLError(msg)

    undine_settings.SCHEMA = create_schema(query=Query)

    query = """
        query {
          broken
          ... @defer {
            example
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert responses == [
        {
            "hasNext": True,
            "data": {"broken": None},
            "errors": [
                {
                    "message": "Broken.",
                    "path": ["broken"],
                    "extensions": {"status_code": 400},
                }
            ],
            "pending": [
                {"id": "0", "path": []},
            ],
        },
        {
            "hasNext": False,
            "incremental": [
                {"id": "0", "data": {"example": "foo"}},
            ],
            "completed": [
                {"id": "0"},
            ],
        },
    ]


async def test_end_to_end__defer__errors_in_subsequent_responses(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    # Each deferred field blocks on its own event so that the responses are released one at a time.
    # Spacing the fields apart with sleeps instead would batch them into one response on a slow machine.
    release = {1: asyncio.Event(), 2: asyncio.Event(), 3: asyncio.Event()}

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            await release[self.points].wait()

            if self.points == 3:
                msg = "dont even try"
                raise GraphQLError(msg)

            if self.points == 2:
                msg = "too slow"
                raise GraphQLError(msg)

            return "slow"

        @slow.optimize
        def slow_optimized(self, data: OptimizationData, info: GQLInfo) -> None:
            return data.only_fields.add("points")

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)

    responses = [(await anext(stream)).json]

    for points in [3, 1, 2]:
        release[points].set()
        responses.append((await anext(stream)).json)

    with pytest.raises(StopAsyncIteration):
        await anext(stream)

    assert len(responses) == 4

    assert responses[0] == {
        "hasNext": True,
        "data": {
            "tasks": [
                {"name": "foo"},
                {"name": "bar"},
                {"name": "baz"},
            ],
        },
        "pending": [
            {"id": "0", "path": ["tasks", 0]},
            {"id": "1", "path": ["tasks", 1]},
            {"id": "2", "path": ["tasks", 2]},
        ],
    }

    assert responses[1] == {
        "hasNext": True,
        "completed": [
            {
                "id": "2",
                "errors": [
                    {
                        "message": "dont even try",
                        "path": ["tasks", 2, "slow"],
                        "extensions": {"status_code": 400},
                    }
                ],
            }
        ],
    }

    assert responses[2] == {
        "hasNext": True,
        "completed": [{"id": "0"}],
        "incremental": [
            {"id": "0", "data": {"slow": "slow"}},
        ],
    }

    assert responses[3] == {
        "hasNext": False,
        "completed": [
            {
                "id": "1",
                "errors": [
                    {
                        "message": "too slow",
                        "path": ["tasks", 1, "slow"],
                        "extensions": {"status_code": 400},
                    },
                ],
            }
        ],
    }


async def test_end_to_end__defer__early_execution(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"
    undine_settings.INCREMENTAL_DELIVERY_EARLY_EXECUTION = True

    started = asyncio.Event()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            started.set()
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo")

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)
    await anext(stream)

    # Deferred work starts, even though the next payload hasn't been requested yet.
    await asyncio.wait_for(started.wait(), timeout=1)

    responses = [response.json async for response in stream]
    assert responses == [
        {
            "hasNext": False,
            "incremental": [{"id": "0", "data": {"slow": "slow"}}],
            "completed": [{"id": "0"}],
        },
    ]


async def test_end_to_end__defer__no_early_execution(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"
    undine_settings.INCREMENTAL_DELIVERY_EARLY_EXECUTION = False

    started = asyncio.Event()

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            started.set()
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo")

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)
    await anext(stream)

    # Deferred work starts only when the next payload is requested.
    await asyncio.sleep(0.05)
    assert not started.is_set()

    responses = [response.json async for response in stream]
    assert responses == [
        {
            "hasNext": False,
            "incremental": [{"id": "0", "data": {"slow": "slow"}}],
            "completed": [{"id": "0"}],
        },
    ]


# Stream directive


async def test_end_to_end__stream(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> list[str]:
            return ["slow"]

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            slow @stream
          }
        }
    """

    responses = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert len(responses) == 2

    assert responses[0] == {
        "hasNext": True,
        "data": {
            "tasks": [
                {"name": "foo", "slow": []},
                {"name": "bar", "slow": []},
                {"name": "baz", "slow": []},
            ],
        },
        "pending": [
            {"id": "0", "path": ["tasks", 0, "slow"]},
            {"id": "1", "path": ["tasks", 1, "slow"]},
            {"id": "2", "path": ["tasks", 2, "slow"]},
        ],
    }

    assert responses[1] == {
        "hasNext": False,
        "completed": [
            {"id": "0"},
            {"id": "1"},
            {"id": "2"},
        ],
        "incremental": [
            {"id": "0", "items": ["slow"]},
            {"id": "1", "items": ["slow"]},
            {"id": "2", "items": ["slow"]},
        ],
    }


async def test_end_to_end__stream__multiple_subsequent_responses(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    # All streams block on a shared event per item index, so that each response carries one item per stream.
    # Spacing the items apart with sleeps instead would batch two indexes into one response on a slow machine.
    release_item = [asyncio.Event(), asyncio.Event(), asyncio.Event()]

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> AsyncIterator[str]:
            for index in range(self.points):
                await release_item[index].wait()
                yield "slow"

        @slow.optimize
        def slow_optimized(self: Field, data: OptimizationData, info: GQLInfo) -> None:
            return data.only_fields.add("points")

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            slow @stream
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)

    responses = [(await anext(stream)).json]

    for event in release_item:
        event.set()
        responses.append((await anext(stream)).json)

    with pytest.raises(StopAsyncIteration):
        await anext(stream)

    # Compare like this to ensure deferred field resolution order doesnt matter for asserts
    assert len(responses) == 4

    assert sorted(responses[0]) == ["data", "hasNext", "pending"]
    assert responses[0]["hasNext"] is True
    assert responses[0]["data"] == {
        "tasks": [
            {"name": "foo", "slow": []},
            {"name": "bar", "slow": []},
            {"name": "baz", "slow": []},
        ],
    }
    assert sorted(responses[0]["pending"], key=operator.itemgetter("id")) == [
        {"id": "0", "path": ["tasks", 0, "slow"]},
        {"id": "1", "path": ["tasks", 1, "slow"]},
        {"id": "2", "path": ["tasks", 2, "slow"]},
    ]

    assert sorted(responses[1]) == ["completed", "hasNext", "incremental"]
    assert responses[1]["hasNext"] is True
    assert responses[1]["completed"] == [{"id": "0"}]
    assert sorted(responses[1]["incremental"], key=operator.itemgetter("id")) == [
        {"id": "0", "items": ["slow"]},
        {"id": "1", "items": ["slow"]},
        {"id": "2", "items": ["slow"]},
    ]

    assert sorted(responses[2]) == ["completed", "hasNext", "incremental"]
    assert responses[2]["hasNext"] is True
    assert responses[2]["completed"] == [{"id": "1"}]
    assert sorted(responses[2]["incremental"], key=operator.itemgetter("id")) == [
        {"id": "1", "items": ["slow"]},
        {"id": "2", "items": ["slow"]},
    ]

    assert sorted(responses[3]) == ["completed", "hasNext", "incremental"]
    assert responses[3]["hasNext"] is False
    assert responses[3]["completed"] == [{"id": "2"}]
    assert responses[3]["incremental"] == [
        {"id": "2", "items": ["slow"]},
    ]


async def test_end_to_end__stream__errors_in_initial_response(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> list[str]:
            return ["slow"]

        @slow.permissions
        def slow_permissions(self: Task, info: GQLInfo, value: list[str]) -> None:
            raise GraphQLPermissionError

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            slow @stream
          }
        }
    """

    response = [response.json async for response in graphql_async.incremental_delivery(query)]

    assert len(response) == 1

    assert response[0] == {
        "hasNext": False,
        "data": None,
        "errors": [
            {
                "message": "Permission denied.",
                "path": ["tasks", 0, "slow"],
                "extensions": {"error_code": "PERMISSION_DENIED", "status_code": 403},
            }
        ],
    }


async def test_end_to_end__stream__errors_in_subsequent_responses(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    # All streams block on a shared event per item index, so that each response carries one item per stream.
    # Spacing the items apart with sleeps instead would batch two indexes into one response on a slow machine.
    release_item = [asyncio.Event(), asyncio.Event()]

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> AsyncIterator[str]:
            if self.points == 1:
                msg = "dont even try"
                raise GraphQLError(msg)

            for index in range(self.points):
                if index == 2:
                    msg = "too slow"
                    raise GraphQLError(msg)

                await release_item[index].wait()
                yield "slow"

        @slow.optimize
        def slow_optimized(self: Field, data: OptimizationData, info: GQLInfo) -> None:
            return data.only_fields.add("points")

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)
    await sync_to_async(TaskFactory.create)(name="bar", points=2)
    await sync_to_async(TaskFactory.create)(name="baz", points=3)

    query = """
        query {
          tasks {
            name
            slow @stream
          }
        }
    """

    stream = graphql_async.incremental_delivery(query)

    # The first stream raises before awaiting anything, so its error needs no release.
    responses = [(await anext(stream)).json, (await anext(stream)).json]

    for event in release_item:
        event.set()
        responses.append((await anext(stream)).json)

    # The third item of the last stream raises only after its second item has been delivered.
    responses.append((await anext(stream)).json)

    with pytest.raises(StopAsyncIteration):
        await anext(stream)

    assert len(responses) == 5

    assert responses[0] == {
        "hasNext": True,
        "data": {
            "tasks": [
                {"name": "foo", "slow": []},
                {"name": "bar", "slow": []},
                {"name": "baz", "slow": []},
            ],
        },
        "pending": [
            {"id": "0", "path": ["tasks", 0, "slow"]},
            {"id": "1", "path": ["tasks", 1, "slow"]},
            {"id": "2", "path": ["tasks", 2, "slow"]},
        ],
    }

    assert responses[1] == {
        "hasNext": True,
        "completed": [
            {
                "id": "0",
                "errors": [
                    {
                        "message": "dont even try",
                        "path": ["tasks", 0, "slow"],
                        "extensions": {"status_code": 400},
                    }
                ],
            }
        ],
    }

    assert responses[2] == {
        "hasNext": True,
        "incremental": [
            {"id": "1", "items": ["slow"]},
            {"id": "2", "items": ["slow"]},
        ],
    }

    assert responses[3] == {
        "hasNext": True,
        "completed": [
            {"id": "1"},
        ],
        "incremental": [
            {"id": "1", "items": ["slow"]},
            {"id": "2", "items": ["slow"]},
        ],
    }

    assert responses[4] == {
        "hasNext": False,
        "completed": [
            {
                "id": "2",
                "errors": [
                    {
                        "message": "too slow",
                        "path": ["tasks", 2, "slow"],
                        "extensions": {"status_code": 400},
                    }
                ],
            },
        ],
    }


# Incremental delivery not requested


async def test_end_to_end__defer__wrong_requested_content_type(graphql_async, undine_settings) -> None:
    undine_settings.ASYNC = True
    undine_settings.GRAPHQL_PATH = "graphql/async/"

    class TaskType(QueryType[Task], auto=False):
        name = Field()

        @Field
        async def slow(self: Task) -> str:
            return "slow"

    class Query(RootType):
        tasks = Entrypoint(TaskType, many=True)

    undine_settings.SCHEMA = create_schema(query=Query)

    await sync_to_async(TaskFactory.create)(name="foo", points=1)

    query = """
        query {
          tasks {
            name
            ... @defer {
              slow
            }
          }
        }
    """

    response = await graphql_async(query)

    assert response.json == {
        "data": None,
        "errors": [
            {
                "message": (
                    "Executing this GraphQL operation would produce multiple payloads (due to @defer or @stream "
                    "directive), but the client did not request incremental delivery. Set the 'Accept' header of "
                    "the request to 'multipart/mixed' to receive an incremental response over HTTP."
                ),
                "path": ["tasks", 0],
                "extensions": {"error_code": "INCREMENTAL_DELIVERY_NOT_REQUESTED", "status_code": 400},
            }
        ],
    }
