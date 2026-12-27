from __future__ import annotations

import base64
from typing import TYPE_CHECKING, TypeGuard, Unpack

from graphql import GraphQLID, GraphQLInterfaceType, GraphQLNonNull
from graphql.type.scalars import serialize_id

from undine.exceptions import InterfaceFieldNodeIDError
from undine.query.interface_type import InterfaceField, InterfaceType

if TYPE_CHECKING:
    from graphql import GraphQLOutputType

    from undine.query.query_type import Field
    from undine.typing import InterfaceFieldParams


__all__ = [
    "Node",
    "NodeIDField",
    "decode_base64",
    "encode_base64",
    "from_global_id",
    "is_node_interface",
    "to_global_id",
]


class NodeIDField(InterfaceField):
    """Field for the `Node` interface that converts primary key into string ID."""

    def __init__(self, **kwargs: Unpack[InterfaceFieldParams]) -> None:
        ref = GraphQLNonNull(GraphQLID)
        kwargs.setdefault("description", "The Global ID of an object.")
        kwargs.setdefault("field_name", "pk")
        super().__init__(ref, **kwargs)

    def check_inheritance(self, field: Field | InterfaceField) -> None:
        # Node ID is special, since it converts any type of primary key into string,
        # so we can assume that it will work even given any model pk type.
        #
        # Guard against interface inheritance losing this check override.
        if isinstance(field, InterfaceField) and not isinstance(field, NodeIDField):
            raise InterfaceFieldNodeIDError(interface=field.interface_type)


class Node(InterfaceType):
    """An interface for objects with Global IDs."""

    id = NodeIDField()


def to_global_id(typename: str, object_id: str | int) -> str:
    """
    Takes a typename and an object ID specific to that type,
    and returns a "Global ID" that is unique among all types.
    """
    return encode_base64(f"ID:{typename}:{serialize_id(object_id)}")


def from_global_id(global_id: str) -> tuple[str, str | int]:
    """
    Takes the "Global ID" created by `to_global_id`,
    and returns the typename and object ID used to create it.
    """
    global_id = decode_base64(global_id)
    _, typename, object_id = global_id.split(":")
    if object_id.isdigit():
        return typename, int(object_id)
    return typename, object_id


def encode_base64(string: str) -> str:
    return base64.b64encode(string.encode("utf-8")).decode("ascii")


def decode_base64(string: str) -> str:
    return base64.b64decode(string.encode("ascii")).decode("utf-8")


def is_node_interface(field_type: GraphQLOutputType) -> TypeGuard[GraphQLInterfaceType]:
    return (
        isinstance(field_type, GraphQLInterfaceType)  # comment here for better formatting
        and field_type.name == "Node"
        and "id" in field_type.fields
    )
