from __future__ import annotations

import ast

from tests.test_architecture.helpers import (
    LAYER_ASSIGNMENTS,
    LISTED_EXCEPTIONS,
    RE_EXPORTING_PACKAGES,
    UNDINE_ROOT,
    feature_package_of,
    find_cycles,
    find_import_edges,
    find_modules,
    has_re_exports,
    is_re_export_only,
    layer_index,
    layer_of,
)


def test_architecture__every_module_has_a_layer() -> None:
    modules = find_modules()

    unassigned = sorted(path for path in modules.values() if layer_of(path) is None)

    assert unassigned == []


def test_architecture__layer_assignments_exist() -> None:
    paths = [UNDINE_ROOT / path for path in LAYER_ASSIGNMENTS]

    missing = sorted(str(path) for path in paths if not path.exists())

    assert missing == []


def test_architecture__imports_go_to_same_layer_or_lower() -> None:
    modules = find_modules()
    edges = find_import_edges(modules)

    violations = [
        f"{edge.describe()} from layer {layer_of(edge.target)!r} into layer {layer_of(edge.source)!r}"
        for edge in edges
        if not edge.type_checking
        and (edge.source, edge.target) not in LISTED_EXCEPTIONS
        and layer_index(edge.target) > layer_index(edge.source)
    ]

    assert not violations, "\n".join(violations)


def test_architecture__no_import_cycles() -> None:
    modules = find_modules()
    edges = find_import_edges(modules)
    runtime_edges = [edge for edge in edges if not edge.type_checking]

    cycles = find_cycles(runtime_edges)

    assert not cycles, "\n".join(" <-> ".join(cycle) for cycle in cycles)


def test_architecture__only_the_package_and_wiring_import_a_feature_package() -> None:
    modules = find_modules()
    edges = find_import_edges(modules)

    violations: list[str] = []
    for edge in edges:
        package = feature_package_of(edge.target)
        if package is None or edge.source.startswith(package) or layer_of(edge.source) == "Wiring":
            continue
        if edge.type_checking or (edge.source, edge.target) in LISTED_EXCEPTIONS:
            continue
        violations.append(f"{edge.describe()} from feature package '{package}'")

    assert not violations, "\n".join(violations)


def test_architecture__no_imports_from_the_package_root() -> None:
    modules = find_modules()
    edges = find_import_edges(modules)

    violations = [edge.describe() for edge in edges if edge.target == "__init__.py" and edge.source != "__init__.py"]

    assert not violations, "\n".join(violations)


def test_architecture__init_files_only_re_export() -> None:
    modules = find_modules()
    init_paths = sorted(path for path in modules.values() if path.endswith("__init__.py"))

    violations: list[str] = []
    for path in init_paths:
        tree = ast.parse((UNDINE_ROOT / path).read_text(encoding="utf-8"))
        if not is_re_export_only(tree):
            violations.append(f"undine/{path} has code other than re-exports")
        elif path not in RE_EXPORTING_PACKAGES and has_re_exports(tree):
            violations.append(f"undine/{path} re-exports from an internal package")

    assert not violations, "\n".join(violations)


def test_architecture__listed_exceptions_are_used() -> None:
    modules = find_modules()
    edges = find_import_edges(modules)
    used = {(edge.source, edge.target) for edge in edges}

    unused = sorted(LISTED_EXCEPTIONS - used)

    assert unused == []
