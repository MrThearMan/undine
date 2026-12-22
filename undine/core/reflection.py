from __future__ import annotations

import asyncio
import dataclasses
import inspect
import itertools
import sys
import types
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Generator
from enum import Enum
from functools import partial
from traceback import format_tb
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    NamedTuple,
    Protocol,
    TypeAliasType,
    TypeGuard,
    Union,
    get_args,
    get_origin,
)

from asgiref.sync import sync_to_async
from graphql import GraphQLResolveInfo

from undine.exceptions import FunctionSignatureParsingError, UnionTypeMultipleTypesError
from undine.settings import undine_settings
from undine.typing import GQLInfo, LiteralArg, ParametrizedType

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Hashable, Iterable, Sequence
    from types import FrameType, TracebackType

    from graphql.pyutils import AwaitableOrValue

    from undine.typing import Lambda


__all__ = [
    "FunctionEqualityWrapper",
    "RootAndInfoParams",
    "as_coroutine_func_if_not",
    "async_enumerate",
    "cache_signature_if_function",
    "can_be_literal_arg",
    "cancel_awaitable",
    "default_implementation",
    "get_all_subclasses",
    "get_enum_from_string",
    "get_flattened_generic_params",
    "get_instance_name",
    "get_members",
    "get_non_null_type",
    "get_root_and_info_params",
    "get_signature",
    "get_traceback",
    "get_wrapped_func",
    "has_callable_attribute",
    "is_annotated",
    "is_generic_list",
    "is_lambda",
    "is_list_of",
    "is_namedtuple",
    "is_not_required_type",
    "is_overridden",
    "is_protocol",
    "is_required_type",
    "is_same_func",
    "is_subclass",
    "is_union_origin",
    "reverse_enumerate",
    "sort_by_mro",
    "unwrap_type_alias",
]


try:  # pragma: no cover
    from typing import is_protocol
except ImportError:  # pragma: no cover

    def is_protocol(tp: type, /) -> bool:
        """Check if the given type is a Protocol."""
        return isinstance(tp, type) and getattr(tp, "_is_protocol", False) and tp != Protocol


def get_members[T](obj: object, type_: type[T]) -> dict[str, T]:
    """Get members of the given object that are instances of the given type."""
    return dict(inspect.getmembers(obj, lambda x: isinstance(x, type_)))


def default_implementation[T: Callable[..., Any]](func: T) -> T:
    """Mark a method as the library default, so that `is_overridden` can tell when a subclass replaces it."""
    func.__undine_default_implementation__ = True  # type: ignore[attr-defined]
    return func


def is_overridden(method: Callable[..., Any]) -> bool:
    """Check if the given method replaces a library default marked with `default_implementation`."""
    func = get_wrapped_func(method)
    return not getattr(func, "__undine_default_implementation__", False)


def get_wrapped_func(func: Callable[..., Any]) -> Callable[..., Any]:
    """
    Get the inner function of a partial function, classmethod, staticmethod, property,
    or a function wrapped with `functools.wraps`.
    """
    while True:
        if hasattr(func, "__wrapped__"):  # Wrapped with functools.wraps
            func = func.__wrapped__
            continue
        if isinstance(func, partial):
            func = func.func
            continue
        if inspect.ismethod(func) and hasattr(func, "__func__"):
            func = func.__func__
            continue
        if isinstance(func, property):
            func = func.fget
            continue
        break
    return func


def unwrap_type_alias(type_hint: Any) -> Any:
    """Get the value of the given type alias, or return the type hint itself if it's not a type alias."""
    while isinstance(type_hint, TypeAliasType):
        type_hint = type_hint.__value__
    return type_hint


def get_origin_or_noop[T](type_hint: T) -> T:
    """
    Get the unsubscripted version of the given type hint,
    or return the type hint itself if it's not unsubscripted.
    """
    return get_origin(type_hint) or type_hint


def get_flattened_generic_params(tp: Any) -> tuple[Any, ...]:
    """
    Get all generic parameters of the given type.
    Flattens any union types.
    """
    return tuple(a for arg in get_args(tp) for a in (get_args(arg) if isinstance(arg, types.UnionType) else (arg,)))


def get_all_subclasses[T](cls: type[T]) -> list[type[T]]:
    all_subclasses: list[type[T]] = []

    for subclass in cls.__subclasses__():
        all_subclasses.append(subclass)
        all_subclasses.extend(get_all_subclasses(subclass))

    return all_subclasses


def get_enum_from_string[T: Enum](enum_type: type[T], value: str | T) -> T:
    """Get an enum value from a string, allowing either the enum value or the string representation of the value."""
    try:
        return enum_type(value)
    except ValueError:
        try:
            return enum_type[value]  # type: ignore[index]
        except KeyError:
            msg = f"Invalid value for enum {enum_type.__name__}: {value!r}"
            raise ValueError(msg) from None


def get_non_null_type(type_: type) -> Any:
    """
    Get a non-null version of a given python type.
    If type is a Union, the Union must have exactly two members, one of which is a None.
    """
    # Remove any 'Required' or 'NotRequired' wrappers.
    bare_type = type_
    if is_required_type(type_) or is_not_required_type(type_):
        bare_type = type_.__args__[0]

    origin = get_origin(bare_type)
    if not is_union_origin(origin):
        return bare_type

    args = get_flattened_generic_params(bare_type)
    if types.NoneType in args:
        args = tuple(arg for arg in args if arg is not types.NoneType)

    if len(args) > 1:
        raise UnionTypeMultipleTypesError(args=args)

    return args[0]


def cache_signature_if_function(value: Callable[..., Any], *, depth: int = 0) -> Callable[..., Any]:
    """
    Cache signature of the given value if it's a known function type.
    This allows calling `get_signature` later without knowing the function globals or locals.

    :param value: The value to cache the signature of.
    :param depth: How many function calls deep is the code calling this method compared to the parsed function?
    :returns: The "unwrapped" function, if it was a know function type, otherwise the value as is.
    """
    value = get_wrapped_func(value)
    if isinstance(value, types.FunctionType):
        get_signature(value, depth=depth + 1)
    return value


class _SignatureParser:
    """
    Parse the signature of a function.

    Parsed signatures are cached so that subsequent queries for the same function
    don't need to know the globals or locals of the function scope to resolve it.
    """

    def __init__(self) -> None:
        self.cache: dict[types.FunctionType | Callable[..., Any], inspect.Signature] = {}

    def __call__(self, func: types.FunctionType | Callable[..., Any], /, *, depth: int = 0) -> inspect.Signature:
        """
        Parse the signature

        :param func: The function to parse.
        :param depth: How many function calls deep is the code calling this method compared to the parsed function?
        """
        if func in self.cache:
            return self.cache[func]

        depth += 1
        frame: FrameType = sys._getframe(depth)

        # Add some common stuff to globals so that we don't encounter as many NameErrors
        # when parsing signatures if these type hints are in a `TYPE_CHECKING` block.
        extra_globals: dict[str, Any] = {
            "AsyncIterable": AsyncIterable,
            "AsyncIterator": AsyncIterator,
            "AsyncGenerator": AsyncGenerator,
            "GraphQLResolveInfo": GraphQLResolveInfo,
            "GQLInfo": GQLInfo,
            "Any": Any,
        }

        frame_locals: dict[str, Any] = dict(frame.f_locals)
        frame_globals: dict[str, Any] = frame.f_globals | extra_globals

        # Check if previous frames are in the same file and collect their locals.
        depth += 1
        prev_frame: FrameType = sys._getframe(depth)
        while prev_frame.f_code.co_filename == frame.f_code.co_filename:
            frame_locals = dict(prev_frame.f_locals) | frame_locals  # order matters!
            depth += 1
            prev_frame = sys._getframe(depth)

        try:
            sig = inspect.signature(func, eval_str=True, globals=frame_globals, locals=frame_locals)
        except NameError as error:
            raise FunctionSignatureParsingError(name=error.name, func=func) from error

        self.cache[func] = sig
        return sig


get_signature = _SignatureParser()


def has_callable_attribute(obj: object, name: str) -> bool:
    """Check if the given object has a callable attribute with the given name."""
    return hasattr(obj, name) and callable(getattr(obj, name))


def is_subclass[T: type](obj: object, cls: T) -> TypeGuard[T]:
    """Check if the given object is a subclass of the given class."""
    return isinstance(obj, type) and issubclass(obj, cls)  # type: ignore[arg-type]


def is_list_of[T](value: Any, cls: type[T], *, allow_empty: bool = False) -> TypeGuard[list[T]]:
    """
    Check if the value is a homogeneous list of the given type.
    List must have at least one item to be considered a list of the given type, unless `allow_empty` is True.
    """
    max_length = 0 if allow_empty else 1
    return isinstance(value, list) and len(value) >= max_length and all(isinstance(item, cls) for item in value)  # type: ignore[arg-type]


def is_generic_list(type_: type) -> TypeGuard[types.GenericAlias]:
    """Check if the given type is a generic list, i.e., `list[str]`."""
    return isinstance(type_, types.GenericAlias) and issubclass(type_.__origin__, list)  # type: ignore[arg-type]


def is_lambda(func: Callable[..., Any]) -> TypeGuard[Lambda]:
    """Check if the given function is a lambda function."""
    return isinstance(func, types.LambdaType) and func.__name__ == "<lambda>"


def is_union_origin(type_: Any) -> TypeGuard[types.UnionType]:
    """
    Check if the given type is the origin of a union.

    Required for backwards compatibility before Python 3.14,
    where origin of `Union[str, int]` and `str | int` are not the same.
    """
    return type_ is types.UnionType or type_ is Union


def is_required_type(type_: Any) -> TypeGuard[ParametrizedType]:
    """Check if the given type is a TypedDict `Required` type."""
    return isinstance(type_, ParametrizedType.__value__) and getattr(type_.__origin__, "_name", None) == "Required"  # type: ignore[misc]


def is_not_required_type(type_: Any) -> TypeGuard[ParametrizedType]:
    """Check if the given type is a TypedDict `NotRequired` type."""
    return isinstance(type_, ParametrizedType.__value__) and getattr(type_.__origin__, "_name", None) == "NotRequired"  # type: ignore[misc]


def is_namedtuple(obj: Any) -> TypeGuard[type[NamedTuple]]:
    """Check if the given object is a namedtuple class or not."""
    return (  # type: ignore[return-value]
        is_subclass(obj, tuple)
        and getattr(obj, "_fields", None) is not None
        and getattr(obj, "_field_defaults", None) is not None
        and getattr(obj, "_asdict", None) is not None
    )


def is_annotated(obj: Any) -> TypeGuard[Annotated]:
    """Check if the given object is an `Annotated` instance or not."""
    return get_origin_or_noop(obj) is Annotated


def is_same_func(
    func_1: types.FunctionType | Callable[..., Any],
    func_2: types.FunctionType | Callable[..., Any],
    /,
) -> bool:
    """
    Check if the given functions are the same function.
    Handles partial functions and functions wrapped with `functools.wraps`.
    """
    return get_wrapped_func(func_1) == get_wrapped_func(func_2)


def can_be_literal_arg(key: Any) -> TypeGuard[LiteralArg]:
    return isinstance(key, LiteralArg.__value__)


def get_instance_name() -> str:
    """
    Perform some python black magic to find the name of the variable
    to which an instance of a class is being assigned to.
    Should be used in the '__init__' method.

    Note: This only works if the instance initializer is called on the
    same line as the variable its defined to.
    """
    frame = sys._getframe(2)
    source = inspect.findsource(frame)[0]
    line = source[frame.f_lineno - 1]
    definition = line.split("=", maxsplit=1)[0]
    return definition.split(":", maxsplit=1)[0].strip()


class FunctionEqualityWrapper[T]:
    """
    Adds equality checks for a function based on the provided context.
    Function is equal to another function if it's also wrapped with this class
    and the provided contexts are equal.
    """

    def __init__(self, func: Callable[[], T], context: Hashable) -> None:
        self.func = func
        self.context = context

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, type(self)):
            return NotImplemented
        return self.context == other.context

    def __hash__(self) -> int:
        return hash(self.context)

    def __call__(self) -> T:
        return self.func()


def get_root_and_info_params(func: types.FunctionType | Callable[..., Any], *, depth: int = 0) -> RootAndInfoParams:
    """
    Inspect the function signature to figure out which parameters are
    the root and info parameters of a GraphQL resolver function, if any.

    `root_param` is the first parameter of the function if it's named `self`, `cls`,
    or the name configured with the `RESOLVER_ROOT_PARAM_NAME` setting (`root` by default).

    `info_param` is annotated as `GraphQLResolveInfo` or `GQLInfo` if it exists,
    and is usually the second parameter of the function, but can also be in any
    other position other than first.
    """
    sig = get_signature(func, depth=depth + 1)

    root_param: str | None = None
    info_param: str | None = None
    for i, param in enumerate(sig.parameters.values()):
        if i == 0 and param.name in {"self", "cls", undine_settings.RESOLVER_ROOT_PARAM_NAME}:
            root_param = param.name

        elif get_origin_or_noop(param.annotation) in {GraphQLResolveInfo, GQLInfo}:
            info_param = param.name
            break

    return RootAndInfoParams(root_param=root_param, info_param=info_param)


def reverse_enumerate[T](sequence: Sequence[T]) -> Generator[tuple[int, T], None, None]:
    """
    Enumerate the given sequence in reverse order.
    Using this allows using `.pop(index)` on the sequence to remove the iterated item if needed.

    >>> x = ["a", "b", "c"]
    >>> for i, item in reverse_enumerate(x):
    >>>     x.pop(i)
    """
    for index in range(len(sequence) - 1, -1, -1):
        yield index, sequence[index]


async def async_enumerate[T](it: AsyncIterable[T]) -> AsyncGenerator[tuple[int, T], None]:
    """Enumerate the given async iterable."""
    counter = itertools.count()
    async for item in it:
        yield next(counter), item


def sort_by_mro[T](classes: Iterable[type[T]]) -> list[type[T]]:
    """
    Sorts a list of classes so that subclasses appear above their parents.
    If classes are unrelated, their relative order is preserved.
    """
    class_set = set(classes)
    sorted_list: list[type[T]] = []
    visited: set[type[T]] = set()

    def visit(cls: type[T]) -> None:
        if cls in visited or cls not in class_set:
            return

        for base in cls.__mro__[1:]:
            if base in class_set:
                visit(base)

        if cls not in visited:  # pragma: no branch
            visited.add(cls)
            sorted_list.append(cls)

    for cls_ in classes:
        visit(cls_)

    return sorted_list[::-1]


def get_traceback(traceback: TracebackType) -> list[str]:
    """Format the given traceback into a list of strings."""
    return [subline for line in format_tb(traceback) for subline in line.split("\n")]


def as_coroutine_func_if_not[**P, T](func: Callable[P, AwaitableOrValue[T]], /) -> Callable[P, Awaitable[T]]:
    """Convert function to a coroutine function using sync_to_async if needed."""
    if inspect.iscoroutinefunction(func):
        return func
    return sync_to_async(func)  # type: ignore[arg-type]


def cancel_awaitable(value: Awaitable) -> None:
    """Cancel the given awaitable."""
    if isinstance(value, types.CoroutineType):
        value.close()
        return

    if isinstance(value, asyncio.Future):
        value.cancel()
        return


class delegate_to_subgenerator:  # noqa: N801
    """
    Allows delegating how a generator exits to a subgenerator.

    >>> def subgenerator():
    ...     for _ in range(2):
    ...         yield
    >>>
    >>> def generator():
    >>>     with delegate_to_subgenerator(subgenerator()) as sub:
    ...         for _ in sub:
    ...             yield
    >>>
    >>> for item in generator():
    ...     pass

    If the generator exits normally, the subgenerator will be closed.
    If the generator exits with an exception, the error is propagated to the subgenerator
    so that it may handle the error.
    """

    def __init__(self, gen: Generator[None, None, None] | AsyncGenerator[None, None]) -> None:
        """
        Allows delegating how a generator exits to a subgenerator.

        :param gen: The generator to delegate to. If generator is an async generator,
                    must use `async with` syntax to delegate. For regular generators,
                    plain `with` syntax must be used.
        """
        self.gen = gen

    def __enter__(self) -> Generator[None, None, None]:
        if not isinstance(self.gen, Generator):
            msg = "Given object is not a Generator"
            raise TypeError(msg)

        return self.gen

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        if not isinstance(self.gen, Generator):  # type: ignore[unreachable]
            msg = "Given object is not a Generator"
            raise TypeError(msg)

        # If no exception was raised, close the generator.
        if exc_type is None:
            self.gen.close()
            return False

        # Otherwise, allow the subgenerator to handle the exception.
        # This has mostly been copied from `contextlib._GeneratorContextManager.__exit__`.
        if exc_value is None:
            exc_value = exc_type()

        try:
            self.gen.throw(exc_value)

        except StopIteration as error:
            return error is not exc_value

        except RuntimeError as error:
            if error is exc_value:
                error.__traceback__ = traceback
                return False
            if isinstance(exc_value, StopIteration) and error.__cause__ is exc_value:
                exc_value.__traceback__ = traceback
                return False
            raise

        except BaseException as error:
            if error is not exc_value:
                raise
            error.__traceback__ = traceback
            return False

        try:
            msg = "generator didn't stop after throw()"
            raise RuntimeError(msg)
        finally:
            self.gen.close()

    async def __aenter__(self) -> AsyncGenerator[None, None]:
        if not isinstance(self.gen, AsyncGenerator):
            msg = "Given object is not an AsyncGenerator"
            raise TypeError(msg)

        return self.gen

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        if not isinstance(self.gen, AsyncGenerator):
            msg = "Given object is not an AsyncGenerator"
            raise TypeError(msg)

        # If no exception was raised, close the generator.
        if exc_type is None:
            await self.gen.aclose()
            return False

        # Otherwise, allow the subgenerator to handle the exception.
        # This has mostly been copied from `contextlib._AsyncGeneratorContextManager.__aexit__`.
        if exc_value is None:
            exc_value = exc_type()

        try:
            await self.gen.athrow(exc_value)

        except StopAsyncIteration as error:
            return error is not exc_value

        except RuntimeError as error:
            if error is exc_value:
                error.__traceback__ = traceback
                return False
            if isinstance(exc_value, (StopIteration, StopAsyncIteration)) and error.__cause__ is exc_value:
                exc_value.__traceback__ = traceback
                return False
            raise

        except BaseException as error:
            if error is not exc_value:
                raise
            error.__traceback__ = traceback
            return False

        try:
            msg = "generator didn't stop after athrow()"
            raise RuntimeError(msg)
        finally:
            await self.gen.aclose()


@dataclasses.dataclass(frozen=True, slots=True)
class RootAndInfoParams:
    root_param: str | None
    info_param: str | None
