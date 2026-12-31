from __future__ import annotations

import pytest
from graphql import GraphQLError, GraphQLField, GraphQLObjectType, GraphQLSchema, GraphQLString

from example_project.app.models import Task
from undine import Entrypoint, Field, MutationType, QueryType, RootType, create_schema
from undine.exceptions import UndineErrorGroup
from undine.gql.type_registry import GRAPHQL_REGISTRY
from undine.relay import Node
from undine.schema.create import sort_schema_types


def test_create_schema() -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task]): ...

    class Query(RootType):
        task = Entrypoint(TaskType)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    schema = create_schema(query=Query, mutation=Mutation)

    assert isinstance(schema.query_type, GraphQLObjectType)
    assert schema.query_type.name == "Query"
    assert sorted(schema.query_type.fields) == ["task"]

    assert isinstance(schema.mutation_type, GraphQLObjectType)
    assert schema.mutation_type.name == "Mutation"
    assert sorted(schema.mutation_type.fields) == ["createTask"]


def test_create_schema__registered() -> None:
    assert "Query" not in GRAPHQL_REGISTRY
    assert "Mutation" not in GRAPHQL_REGISTRY

    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task]): ...

    class Query(RootType):
        task = Entrypoint(TaskType)

    class Mutation(RootType):
        create_task = Entrypoint(TaskCreateMutation)

    create_schema(query=Query, mutation=Mutation)

    assert "Query" in GRAPHQL_REGISTRY
    assert isinstance(GRAPHQL_REGISTRY["Query"], GraphQLObjectType)

    assert "Mutation" in GRAPHQL_REGISTRY
    assert isinstance(GRAPHQL_REGISTRY["Mutation"], GraphQLObjectType)


def test_create_schema__descriptions() -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task]): ...

    class Query(RootType):
        """Query description."""

        task = Entrypoint(TaskType)

    class Mutation(RootType):
        """Mutation description."""

        create_task = Entrypoint(TaskCreateMutation)

    schema = create_schema(query=Query, mutation=Mutation, description="Description.")

    assert schema.description == "Description."
    assert schema.query_type.description == "Query description."
    assert schema.mutation_type.description == "Mutation description."


def test_create_schema__extensions() -> None:
    class TaskType(QueryType[Task], auto=False):
        name = Field()

    class TaskCreateMutation(MutationType[Task]): ...

    class Query(RootType, extensions={"foo": "2"}):
        task = Entrypoint(TaskType)

    class Mutation(RootType, extensions={"foo": "3"}):
        create_task = Entrypoint(TaskCreateMutation)

    schema = create_schema(
        query=Query,
        mutation=Mutation,
        extensions={"foo": "1"},
    )

    assert schema.extensions == {
        "foo": "1",
        "undine_schema_directives": [],
        "undine_visibility_active": False,
        "undine_request_cache_active": False,
    }
    assert schema.query_type.extensions == {"foo": "2", "undine_root_type": Query}
    assert schema.mutation_type.extensions == {"foo": "3", "undine_root_type": Mutation}


def test_create_schema__query_type_required() -> None:
    with pytest.raises(TypeError):
        create_schema()


def test_sort_schema_types__fallthrough() -> None:
    query_type = GraphQLObjectType("Query", {"field": GraphQLField(GraphQLString)})
    schema = GraphQLSchema(query=query_type)

    # Inject an object that doesn't match any of the known GraphQL type classes.
    class UnknownType:
        name = "Unknown"

    schema.type_map["Unknown"] = UnknownType()  # type: ignore[assignment]

    sort_schema_types(schema)

    assert "Unknown" in schema.type_map


@pytest.mark.django_db
def test_schema_validation__id_not_global_id(undine_settings) -> None:
    class TaskType(QueryType[Task], auto=False, interfaces=[Node]):
        id = Field()

    class Query(RootType):
        task = Entrypoint(TaskType)

    with pytest.raises(UndineErrorGroup) as exc_info:
        create_schema(query=Query)

    assert len(exc_info.value.exceptions) == 1

    exception = exc_info.value.exceptions[0]
    assert isinstance(exception, GraphQLError)
    assert exception.message == "Interface field Node.id expects type ID! but TaskType.id is type BigInt!."
