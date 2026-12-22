from __future__ import annotations

import pytest
from graphql import GraphQLField, GraphQLInterfaceType, GraphQLNonNull, GraphQLString

from undine import InterfaceField, InterfaceType
from undine.exceptions import InterfaceFieldNodeIDError
from undine.relay import from_global_id, to_global_id
from undine.relay.node import NodeIDField, decode_base64, encode_base64, is_node_interface


def test_is_node_interface__true() -> None:

    t = GraphQLInterfaceType("Node", fields={"id": GraphQLField(GraphQLString)})
    assert is_node_interface(t) is True


def test_encode_base64() -> None:
    assert encode_base64("foo") == "Zm9v"


def test_decode_base64() -> None:
    assert decode_base64("Zm9v") == "foo"


def test_to_global_id() -> None:
    assert to_global_id("TaskType", 1) == "SUQ6VGFza1R5cGU6MQ=="


def test_from_global_id() -> None:
    assert from_global_id("SUQ6VGFza1R5cGU6MQ==") == ("TaskType", 1)


def test_from_global_id__string_id() -> None:
    assert from_global_id(to_global_id("TaskType", "abc")) == ("TaskType", "abc")


def test_node_id_field__check_inheritance__raises() -> None:
    class MyInterface(InterfaceType):
        id = InterfaceField(GraphQLNonNull(GraphQLString))

    node_field = NodeIDField()
    existing_field = MyInterface.__field_map__["id"]

    with pytest.raises(InterfaceFieldNodeIDError):
        node_field.check_inheritance(existing_field)


def test_node_id_field__check_inheritance__passes_for_node_id_field() -> None:
    class MyInterface(InterfaceType):
        id = NodeIDField()

    node_field = NodeIDField()
    existing_field = MyInterface.__field_map__["id"]

    node_field.check_inheritance(existing_field)  # should not raise
