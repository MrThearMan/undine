from __future__ import annotations

import pytest

from tests.helpers import exact
from undine.exceptions import GraphQLScalarConversionError
from undine.scalars.big_int import big_int_scalar


@pytest.mark.parametrize("func", [big_int_scalar.parse, big_int_scalar.serialize])
def test_scalar__big_int__unsupported_type(func) -> None:
    msg = "'BigInt' cannot represent value 1.2: Type 'builtins.float' is not supported"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        func(1.2)


@pytest.mark.parametrize("func", [big_int_scalar.parse, big_int_scalar.serialize])
def test_scalar__big_int__bool(func) -> None:
    msg = "'BigInt' cannot represent value True: Type 'builtins.bool' is not supported"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        func(True)  # noqa: FBT003


def test_scalar__big_int__parse__int() -> None:
    assert big_int_scalar.parse(2**31) == 2**31


def test_scalar__big_int__parse__str() -> None:
    assert big_int_scalar.parse("9223372036854775807") == 2**63 - 1


def test_scalar__big_int__parse__str__negative() -> None:
    assert big_int_scalar.parse("-9223372036854775808") == -(2**63)


@pytest.mark.parametrize("value", ["hello world", "1.5", " 1", "1_000", "", "-", "\u0661"])
def test_scalar__big_int__parse__str__not_an_integer(value) -> None:
    msg = f"'BigInt' cannot represent value {value!r}: Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.parse(value)


@pytest.mark.parametrize("value", [2**63, -(2**63) - 1])
def test_scalar__big_int__parse__int__out_of_range(value) -> None:
    msg = f"'BigInt' cannot represent value {value}: Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.parse(value)


def test_scalar__big_int__parse__str__out_of_range() -> None:
    msg = "'BigInt' cannot represent value '9223372036854775808': Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.parse("9223372036854775808")


def test_scalar__big_int__serialize__int() -> None:
    assert big_int_scalar.serialize(2**63 - 1) == "9223372036854775807"


def test_scalar__big_int__serialize__str() -> None:
    assert big_int_scalar.serialize("9223372036854775807") == "9223372036854775807"


def test_scalar__big_int__serialize__int__out_of_range() -> None:
    msg = "'BigInt' cannot represent value 9223372036854775808: Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.serialize(2**63)


def test_scalar__big_int__serialize__str__not_an_integer() -> None:
    msg = "'BigInt' cannot represent value 'hello world': Value is not a valid 64-bit integer"
    with pytest.raises(GraphQLScalarConversionError, match=exact(msg)):
        big_int_scalar.serialize("hello world")
