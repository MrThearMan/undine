from __future__ import annotations

from typing import NamedTuple

import pytest
from graphql import (
    FragmentSpreadNode,
    GraphQLList,
    GraphQLNonNull,
    GraphQLString,
    GraphQLType,
    GraphQLWrappingType,
    Undefined,
    parse,
)

from tests.helpers import parametrize_helper
from undine.gql.types import get_underlying_type, is_non_null_default_value, is_typename_metafield


class Params(NamedTuple):
    input_type: GraphQLWrappingType
    output_type: GraphQLType


@pytest.mark.parametrize(
    **parametrize_helper({
        "list": Params(
            input_type=GraphQLList(GraphQLString),
            output_type=GraphQLString,
        ),
        "non_null": Params(
            input_type=GraphQLNonNull(GraphQLString),
            output_type=GraphQLString,
        ),
        "non_null_list": Params(
            input_type=GraphQLNonNull(GraphQLList(GraphQLString)),
            output_type=GraphQLString,
        ),
        "non_null_list_of_non_null": Params(
            input_type=GraphQLNonNull(GraphQLList(GraphQLNonNull(GraphQLString))),
            output_type=GraphQLString,
        ),
    })
)
def test_graphql_utils__get_underlying_type(input_type, output_type):
    assert get_underlying_type(input_type) == output_type


def test_is_typename_metafield__true() -> None:
    node = parse("{ __typename }").definitions[0].selection_set.selections[0]
    assert is_typename_metafield(node) is True


def test_is_typename_metafield__false__not_field_node() -> None:
    node = FragmentSpreadNode(name=parse("fragment F on T { id }").definitions[0].name)
    assert is_typename_metafield(node) is False


def test_is_non_null_default_value__true() -> None:
    assert is_non_null_default_value("value") is True


def test_is_non_null_default_value__none() -> None:

    assert is_non_null_default_value(None) is False
    assert is_non_null_default_value(Undefined) is False


def test_is_non_null_default_value__unhashable() -> None:
    assert is_non_null_default_value([1, 2, 3]) is True
