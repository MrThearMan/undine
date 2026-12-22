from __future__ import annotations

from graphql import FieldNode, GraphQLField, GraphQLObjectType, GraphQLString
from graphql.language import NameNode
from graphql.pyutils import Path

from tests.helpers import mock_gql_info
from undine.gql.info import get_arguments, get_queried_field_name, pre_evaluate_request_user
from undine.typing import GQLContext


async def test_pre_evaluate_request_user() -> None:

    class MockUser:
        pass

    class MockRequest:
        async def auser(self) -> MockUser:
            return MockUser()

    info = mock_gql_info(context=GQLContext(request=MockRequest()))  # type: ignore[arg-type]
    await pre_evaluate_request_user(info)
    assert hasattr(info.context.request, "_cached_user")


def test_get_arguments() -> None:

    field_name = "myField"
    parent_type = GraphQLObjectType(
        "Query",
        fields={
            field_name: GraphQLField(GraphQLString),
        },
    )
    field_node = FieldNode(
        name=NameNode(value=field_name),
        arguments=(),
        directives=(),
        alias=None,
        selection_set=None,
    )
    info = mock_gql_info(field_name=field_name, parent_type=parent_type, field_nodes=[field_node])
    result = get_arguments(info)
    assert result == {}


def test_get_queried_field_name__aliased() -> None:

    info = mock_gql_info(
        field_name="actualField",
        path=Path(prev=None, key="aliasedField", typename="T"),
    )
    result = get_queried_field_name("actualField", info)
    assert result == "aliasedField"
