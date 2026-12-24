from __future__ import annotations

import configparser
import dataclasses
import hashlib
import tomllib
from typing import TYPE_CHECKING, NoReturn

from mypy.checker import TypeChecker
from mypy.errorcodes import ErrorCode
from mypy.main import CapturableArgumentParser
from mypy.nodes import CallExpr, MemberExpr, SuperExpr, TypeInfo
from mypy.semanal import SemanticAnalyzer
from mypy.typeanal import TypeAnalyser

from mypy_undine.public_api import PUBLIC_MEMBERS, PUBLIC_OBJECTS

if TYPE_CHECKING:
    from collections.abc import Callable

    from mypy.nodes import Context, SymbolTableNode
    from mypy.options import Options
    from mypy.plugin import (
        AnalyzeTypeContext,
        AttributeContext,
        CheckerPluginInterface,
        ClassDefContext,
        FunctionContext,
        MethodContext,
    )
    from mypy.types import Type


__all__ = [
    "CHECK_INTERNALS_OPTION",
    "PUBLIC_NAMES_HASH",
    "UNDINE_INTERNAL",
    "InternalsCheck",
    "read_check_internals_option",
]


UNDINE_INTERNAL = ErrorCode("undine-internal", "Use of Undine internals", "Undine")

CONFIG_SECTION = "mypy.plugins.mypy_undine"
PYPROJECT_TABLE = "mypy_undine"
CHECK_INTERNALS_OPTION = "check_internals"

OWN_PACKAGES = frozenset({"undine", "pytest_undine", "mypy_undine"})


PUBLIC_NAMES = PUBLIC_OBJECTS | PUBLIC_MEMBERS

# Mypy must check user modules again when the public names change, even if no Undine module they use changed.
PUBLIC_NAMES_HASH = hashlib.sha256("\n".join(sorted(PUBLIC_NAMES)).encode()).hexdigest()


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class InternalUse:
    fullname: str
    """Full name where the object or member is defined."""

    member_name: str | None
    """Name of the member, if the use is of a class member."""


def read_check_internals_option(options: Options) -> bool:
    """Read the `check_internals` option from the mypy config file. The check is off by default."""
    if options.config_file is None:
        return False

    if options.config_file.endswith(".toml"):
        with open(options.config_file, "rb") as file:  # noqa: PTH123
            data = tomllib.load(file)
        value = data.get("tool", {}).get(PYPROJECT_TABLE, {}).get(CHECK_INTERNALS_OPTION, False)
        if not isinstance(value, bool):
            msg = f"'{CHECK_INTERNALS_OPTION}' in [tool.{PYPROJECT_TABLE}] must be true or false."
            exit_with_config_error(msg)
        return value

    parser = configparser.ConfigParser()
    parser.read(options.config_file)
    try:
        return parser.getboolean(CONFIG_SECTION, CHECK_INTERNALS_OPTION, fallback=False)
    except ValueError:
        msg = f"'{CHECK_INTERNALS_OPTION}' in [{CONFIG_SECTION}] must be true or false."
        exit_with_config_error(msg)


def exit_with_config_error(msg: str) -> NoReturn:
    # Like other mypy plugins, print the error the same way as mypy does for its own options, and exit with code 2.
    # An exception from a plugin shows as an internal error in mypy, without the message.
    parser = CapturableArgumentParser(prog="(mypy_undine) mypy")
    parser.error(msg)


class InternalsCheck:
    """Reports uses of Undine internals in user code."""

    def __init__(self, *, lookup_fully_qualified: Callable[[str], SymbolTableNode | None]) -> None:
        self.lookup_fully_qualified = lookup_fully_qualified
        # Full names whose types are being analyzed without the check, see `get_type_analyze_hook`.
        self.analyzing: set[str] = set()

    def get_function_hook(self, fullname: str) -> Callable[[FunctionContext], Type] | None:
        internal_use = self.find_internal_use(fullname)
        if internal_use is None:
            return None

        def hook(ctx: FunctionContext) -> Type:
            report_in_checker(ctx.api, internal_use=internal_use, context=ctx.context)
            return ctx.default_return_type

        return hook

    def get_method_hook(self, fullname: str) -> Callable[[MethodContext], Type] | None:
        internal_use = self.find_internal_use(fullname)
        if internal_use is None:
            return None

        def hook(ctx: MethodContext) -> Type:
            report_in_checker(ctx.api, internal_use=internal_use, context=ctx.context)
            return ctx.default_return_type

        return hook

    def get_attribute_hook(self, fullname: str) -> Callable[[AttributeContext], Type] | None:
        internal_use = self.find_internal_use(fullname)
        if internal_use is None:
            return None

        def hook(ctx: AttributeContext) -> Type:
            report_in_checker(ctx.api, internal_use=internal_use, context=ctx.context)
            return ctx.default_attr_type

        return hook

    def get_base_class_hook(self, fullname: str) -> Callable[[ClassDefContext], None] | None:
        internal_use = self.find_internal_use(fullname)
        if internal_use is None:
            return None

        def hook(ctx: ClassDefContext) -> None:
            if not is_own_module(ctx.api.cur_mod_id):
                ctx.api.fail(internal_message(internal_use.fullname), ctx.reason, code=UNDINE_INTERNAL)

        return hook

    def get_type_analyze_hook(self, fullname: str) -> Callable[[AnalyzeTypeContext], Type] | None:
        if fullname in self.analyzing:
            return None

        internal_use = self.find_internal_use(fullname)
        if internal_use is None:
            return None

        def hook(ctx: AnalyzeTypeContext) -> Type:
            # A type analyze hook must return the analyzed type. Analyze it again
            # while this hook is turned off for the name, so that mypy analyzes it as usual.
            self.analyzing.add(fullname)
            try:
                analyzed = ctx.api.analyze_type(ctx.type)
            finally:
                self.analyzing.discard(fullname)

            if is_user_type_analysis(ctx):
                ctx.api.fail(internal_message(internal_use.fullname), ctx.context, code=UNDINE_INTERNAL)
            return analyzed

        return hook

    def find_internal_use(self, fullname: str) -> InternalUse | None:
        """
        Find the full name where the object or member is defined, if it is an Undine internal.

        For a member, the hooks get the name of the class it is used on, which can be a user subclass.
        Like mypy, find the member from the first class in the MRO that defines it.
        """
        owner_name, _, member_name = fullname.rpartition(".")
        owner = self.find_type_info(owner_name)

        if owner is None:
            if is_internal(fullname, public_names=PUBLIC_OBJECTS):
                return InternalUse(fullname=fullname, member_name=None)
            return None

        defining_class = find_defining_class(owner, member_name=member_name)
        if defining_class is None:
            return None

        defining_name = f"{defining_class.fullname}.{member_name}"
        if is_internal(defining_name, public_names=PUBLIC_NAMES):
            return InternalUse(fullname=defining_name, member_name=member_name)
        return None

    def find_type_info(self, fullname: str) -> TypeInfo | None:
        if not fullname:
            return None

        symbol_table_node = self.lookup_fully_qualified(fullname)
        if symbol_table_node is None or not isinstance(symbol_table_node.node, TypeInfo):
            return None

        return symbol_table_node.node


def find_defining_class(info: TypeInfo, *, member_name: str) -> TypeInfo | None:
    classes = list(info.mro)
    if info.metaclass_type is not None:
        classes.extend(info.metaclass_type.type.mro)

    for cls in classes:
        symbol_table_node = cls.names.get(member_name)
        # Another plugin, such as the django-stubs plugin, adds members that are the API of its own library.
        if symbol_table_node is not None and not symbol_table_node.plugin_generated:
            return cls
    return None


def is_internal(fullname: str, *, public_names: frozenset[str]) -> bool:
    return fullname.split(".", maxsplit=1)[0] == "undine" and fullname not in public_names


def is_own_module(module_name: str) -> bool:
    return module_name.split(".", maxsplit=1)[0] in OWN_PACKAGES


def is_user_type_analysis(ctx: AnalyzeTypeContext) -> bool:
    # The plugin interface of the type analyzer does not give the current module, but the semantic analyzer has it.
    if not isinstance(ctx.api, TypeAnalyser) or not isinstance(ctx.api.api, SemanticAnalyzer):
        return True
    return not is_own_module(ctx.api.api.cur_mod_id)


def report_in_checker(api: CheckerPluginInterface, *, internal_use: InternalUse, context: Context) -> None:
    if isinstance(api, TypeChecker) and is_own_module(api.tree.fullname):
        return
    if internal_use.member_name is not None and not names_member(context, member_name=internal_use.member_name):
        return
    api.fail(internal_message(internal_use.fullname), context, code=UNDINE_INTERNAL)


def names_member(context: Context, *, member_name: str) -> bool:
    """
    Whether the code names the member, as in `obj.member` or `super().member`. Python calls many dunder methods
    without naming them, for example for operators, class definitions and descriptors. Those are not reported.
    """
    if isinstance(context, CallExpr):
        context = context.callee
    # Expressions that mypy creates itself, such as the `__init_subclass__` call for a class definition, have no line.
    if context.line < 1:
        return False
    return isinstance(context, MemberExpr | SuperExpr) and context.name == member_name


def internal_message(fullname: str) -> str:
    return f'"{fullname}" is internal to Undine and can change without notice.'
