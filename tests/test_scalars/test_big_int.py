from __future__ import annotations

from typing import Any, NamedTuple

import pytest

from tests.helpers import exact, parametrize_helper
from undine.exceptions import GraphQLScalarConversionError
from undine.scalars.big_int import big_int_scalar


class Params(NamedTuple):
    value: Any
    expected: Any


class FuncParams(NamedTuple):
    func: Any


FUNCS = {
    "parse": FuncParams(func=big_int_scalar.parse),
    "serialize": FuncParams(func=big_int_scalar.serialize),
}


INVALID = {
    "word": Params(value="hello world", expected="'hello world'"),
    "decimal": Params(value="1.5", expected="'1.5'"),
    "whitespace": Params(value=" 1", expected="' 1'"),
    "underscore": Params(value="1_000", expected="'1_000'"),
    "empty": Params(value="", expected="''"),
    "minus only": Params(value="-", expected="'-'"),
    "non-ascii digit": Params(value="\u0661", expected="'\u0661'"),
    "int above max": Params(value=2**63, expected="9223372036854775808"),
    "int below min": Params(value=-(2**63) - 1, expected="-9223372036854775809"),
    "str above max": Params(value="9223372036854775808", expected="'9223372036854775808'"),
    "str below min": Params(value="-9223372036854775809", expected="'-9223372036854775809'"),
}


@pytest.mark.parametrize(**parametrize_helper(FUNCS))
def test_scalar__big_int__unsupported_type(func) -> None:
    msg = "'BigInt' cannot represent value 1.2: Type 'builtins.float' is not supported"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        func(1.2)


@pytest.mark.parametrize(**parametrize_helper(FUNCS))
def test_scalar__big_int__bool(func) -> None:
    msg = "'BigInt' cannot represent value True: Type 'builtins.bool' is not supported"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        func(True)  # noqa: FBT003


@pytest.mark.parametrize(
    **parametrize_helper({
        "int": Params(value=2**31, expected=2**31),
        "int max": Params(value=2**63 - 1, expected=2**63 - 1),
        "int min": Params(value=-(2**63), expected=-(2**63)),
        "str max": Params(value="9223372036854775807", expected=2**63 - 1),
        "str min": Params(value="-9223372036854775808", expected=-(2**63)),
    }),
)
def test_scalar__big_int__parse(value, expected) -> None:
    assert big_int_scalar.parse(value) == expected


@pytest.mark.parametrize(**parametrize_helper(INVALID))
def test_scalar__big_int__parse__invalid(value, expected) -> None:
    msg = f"'BigInt' cannot represent value {expected}: Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.parse(value)


@pytest.mark.parametrize(
    **parametrize_helper({
        "int max": Params(value=2**63 - 1, expected="9223372036854775807"),
        "int min": Params(value=-(2**63), expected="-9223372036854775808"),
        "str max": Params(value="9223372036854775807", expected="9223372036854775807"),
        "str min": Params(value="-9223372036854775808", expected="-9223372036854775808"),
    }),
)
def test_scalar__big_int__serialize(value, expected) -> None:
    assert big_int_scalar.serialize(value) == expected


@pytest.mark.parametrize(**parametrize_helper(INVALID))
def test_scalar__big_int__serialize__invalid(value, expected) -> None:
    msg = f"'BigInt' cannot represent value {expected}: Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.serialize(value)
