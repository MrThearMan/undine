from __future__ import annotations

from typing import TYPE_CHECKING

from mypy.nodes import TypeInfo
from mypy.plugin import Plugin

from mypy_undine.base_class_hooks import get_base_class_hook
from mypy_undine.class_decorator_hooks import get_class_decorator_hook
from mypy_undine.internals import CHECK_INTERNALS_OPTION, PUBLIC_NAMES_HASH, InternalsCheck, read_check_internals_option

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

    from mypy.options import Options
    from mypy.plugin import (
        AnalyzeTypeContext,
        AttributeContext,
        ClassDefContext,
        FunctionContext,
        MethodContext,
        ReportConfigContext,
    )
    from mypy.types import Type


__all__ = [
    "UndinePlugin",
    "plugin",
]


# TODO: Fix line and columns for errors!
class UndinePlugin(Plugin):
    """Mypy plugin for Undine."""

    def __init__(self, options: Options) -> None:
        super().__init__(options)
        self.check_internals = read_check_internals_option(options)
        self.internals_check = InternalsCheck(lookup_fully_qualified=self.lookup_fully_qualified)

    def report_config_data(self, ctx: ReportConfigContext) -> Any:
        if not self.check_internals:
            return {CHECK_INTERNALS_OPTION: False}
        return {CHECK_INTERNALS_OPTION: True, "public_names": PUBLIC_NAMES_HASH}

    def get_base_class_hook(self, fullname: str) -> Callable[[ClassDefContext], None] | None:
        hooks: list[Callable[[ClassDefContext], None]] = []

        type_info = self.get_type_info(fullname=fullname)
        if type_info is not None:
            base_class_hook = get_base_class_hook(type_info)
            if base_class_hook is not None:
                hooks.append(base_class_hook)

        if self.check_internals:
            internals_hook = self.internals_check.get_base_class_hook(fullname)
            if internals_hook is not None:
                hooks.append(internals_hook)

        if not hooks:
            return None

        def hook(ctx: ClassDefContext) -> None:
            for base_class_hook in hooks:
                base_class_hook(ctx)

        return hook

    def get_class_decorator_hook_2(self, fullname: str) -> Callable[[ClassDefContext], bool] | None:
        type_info = self.get_type_info(fullname=fullname)
        if type_info is None:
            return None

        return get_class_decorator_hook(type_info)

    def get_function_hook(self, fullname: str) -> Callable[[FunctionContext], Type] | None:
        if not self.check_internals:
            return None
        return self.internals_check.get_function_hook(fullname)

    def get_method_hook(self, fullname: str) -> Callable[[MethodContext], Type] | None:
        if not self.check_internals:
            return None
        return self.internals_check.get_method_hook(fullname)

    def get_attribute_hook(self, fullname: str) -> Callable[[AttributeContext], Type] | None:
        if not self.check_internals:
            return None
        return self.internals_check.get_attribute_hook(fullname)

    def get_class_attribute_hook(self, fullname: str) -> Callable[[AttributeContext], Type] | None:
        if not self.check_internals:
            return None
        return self.internals_check.get_attribute_hook(fullname)

    def get_type_analyze_hook(self, fullname: str) -> Callable[[AnalyzeTypeContext], Type] | None:
        if not self.check_internals:
            return None
        return self.internals_check.get_type_analyze_hook(fullname)

    # Helpers

    def get_type_info(self, *, fullname: str) -> TypeInfo | None:
        symbol_table_node = self.lookup_fully_qualified(fullname)
        if symbol_table_node is None:
            return None

        symbol_node = symbol_table_node.node
        if not isinstance(symbol_node, TypeInfo):
            return None

        return symbol_node


def plugin(_version: str) -> type[Plugin]:
    return UndinePlugin
