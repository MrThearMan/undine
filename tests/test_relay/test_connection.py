from __future__ import annotations

from graphql import GraphQLField, GraphQLNonNull, GraphQLObjectType, GraphQLString

from example_project.app.models import Project, Task
from undine import InterfaceField, InterfaceType, QueryType, UnionType
from undine.relay import Connection
from undine.relay.connection import is_connection, is_edge, is_page_info


def test_is_connection__true() -> None:

    t = GraphQLObjectType(
        "FooConnection",
        fields=lambda: {
            "pageInfo": GraphQLField(GraphQLString),
            "edges": GraphQLField(GraphQLString),
        },
    )
    assert is_connection(t) is True


def test_is_connection__false() -> None:

    t = GraphQLObjectType("Foo", fields={"name": GraphQLField(GraphQLString)})
    assert is_connection(t) is False


def test_is_edge__true() -> None:

    t = GraphQLObjectType(
        "FooEdge",
        fields=lambda: {
            "cursor": GraphQLField(GraphQLString),
            "node": GraphQLField(GraphQLString),
        },
    )
    assert is_edge(t) is True


def test_is_page_info__true() -> None:

    t = GraphQLObjectType(
        "PageInfo",
        fields=lambda: {
            "hasNextPage": GraphQLField(GraphQLString),
            "hasPreviousPage": GraphQLField(GraphQLString),
            "startCursor": GraphQLField(GraphQLString),
            "endCursor": GraphQLField(GraphQLString),
        },
    )
    assert is_page_info(t) is True


def test_connection__query_type() -> None:
    class TaskType(QueryType[Task]): ...

    conn = Connection(TaskType)
    assert conn.query_type is TaskType
    assert conn.union_type is None
    assert conn.interface_type is None


def test_connection__union_type() -> None:
    class TaskType(QueryType[Task]): ...

    class ProjectType(QueryType[Project]): ...

    class Searchable(UnionType[TaskType, ProjectType]): ...

    conn = Connection(Searchable)
    assert conn.query_type is None
    assert conn.union_type is Searchable
    assert conn.interface_type is None


def test_connection__interface_type() -> None:
    class Named(InterfaceType):
        name = InterfaceField(GraphQLNonNull(GraphQLString))

    conn = Connection(Named)
    assert conn.query_type is None
    assert conn.union_type is None
    assert conn.interface_type is Named
