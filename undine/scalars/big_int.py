from __future__ import annotations

from inspect import cleandoc
from typing import NoReturn

from undine.exceptions import GraphQLScalarInvalidValueError, GraphQLScalarTypeNotSupportedError

from ._definition import ScalarType

__all__ = [
    "big_int_scalar",
]


MIN_BIG_INT = -(2**63)
MAX_BIG_INT = 2**63 - 1


big_int_scalar: ScalarType[int, str] = ScalarType(
    name="BigInt",
    description=cleandoc(
        """
        Represents a 64-bit signed integer as a string, so that clients can keep its exact value.
        Accepts both a string and an integer as input.
        Maps to the Python `int` type.
        """
    ),
)

GraphQLBigInt = big_int_scalar.as_graphql_scalar()


@big_int_scalar.parse.register
def _(value: int) -> int:
    return _validate_range(value)


@big_int_scalar.parse.register
def _(value: str) -> int:
    return _validate_range(_parse_integer_string(value))


@big_int_scalar.serialize.register
def _(value: int) -> str:
    return str(_validate_range(value))


@big_int_scalar.serialize.register
def _(value: str) -> str:
    return str(_validate_range(_parse_integer_string(value)))


# 'bool' is a subclass of 'int', but 'True' and 'False' are not integers in GraphQL.
@big_int_scalar.serialize.register  # type: ignore[arg-type]
@big_int_scalar.parse.register
def _(value: bool) -> NoReturn:  # noqa: FBT001
    raise GraphQLScalarTypeNotSupportedError(input_type=type(value))


def _parse_integer_string(value: str) -> int:
    # 'int()' also accepts whitespace, underscores and non-ASCII digits, which are not valid here.
    digits = value.removeprefix("-")
    if not (digits.isascii() and digits.isdigit()):
        raise GraphQLScalarInvalidValueError(typename="64-bit integer")
    return int(value)


def _validate_range(value: int) -> int:
    if not MIN_BIG_INT <= value <= MAX_BIG_INT:
        raise GraphQLScalarInvalidValueError(typename="64-bit integer")
    return value
