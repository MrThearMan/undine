from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

UNDINE_ROOT = Path(__file__).resolve().parent.parent.parent / "undine"

# Bottom to top. A module may import from its own layer and from the layers below it.
LAYERS = [
    "Foundation",
    "Schema building blocks",
    "Resolution",
    "Operation",
    "Schema assembly",
    "Runtime",
    "Edges",
    "Wiring",
]

# Paths are relative to 'undine/'. The longest matching path gives the layer of a module.
LAYER_ASSIGNMENTS = {
    "converters/": "Foundation",
    "core/": "Foundation",
    "db/": "Foundation",
    "exceptions.py": "Foundation",
    "federation/version.py": "Foundation",
    "gql/": "Foundation",
    "integrations/modeltranslation.py": "Foundation",
    "parsers/": "Foundation",
    "settings.py": "Foundation",
    "typing.py": "Foundation",
    "calculation.py": "Schema building blocks",
    "directives.py": "Schema building blocks",
    "entrypoint.py": "Schema building blocks",
    "federation/directives.py": "Schema building blocks",
    "federation/federation_type.py": "Schema building blocks",
    "federation/scalars.py": "Schema building blocks",
    "filtering.py": "Schema building blocks",
    "interface.py": "Schema building blocks",
    "mutation/": "Schema building blocks",
    "ordering.py": "Schema building blocks",
    "pagination.py": "Schema building blocks",
    "query.py": "Schema building blocks",
    "relay/": "Schema building blocks",
    "scalars/": "Schema building blocks",
    "subscriptions/": "Schema building blocks",
    "union.py": "Schema building blocks",
    "dataloaders.py": "Resolution",
    "optimizer/": "Resolution",
    "resolvers/": "Resolution",
    "caching/": "Operation",
    "federation/tracing.py": "Operation",
    "hooks.py": "Operation",
    "validation/": "Operation",
    "visibility/": "Operation",
    "federation/entities.py": "Schema assembly",
    "federation/service.py": "Schema assembly",
    "schema/": "Schema assembly",
    "execution.py": "Runtime",
    "hook_managers.py": "Runtime",
    "http/": "Runtime",
    "persisted_documents/": "Runtime",
    "transport/": "Runtime",
    "federation/": "Edges",
    "integrations/": "Edges",
    "management/": "Edges",
    "__init__.py": "Wiring",
    "apps.py": "Wiring",
    "converters/impl/": "Wiring",
}

# Only the package itself and Wiring may import a feature package.
FEATURE_PACKAGES = [
    "federation/",
    "integrations/",
    "persisted_documents/",
]

# Packages whose '__init__.py' re-exports the user-facing API that the docs show.
# Other packages are internal and have no re-exports.
RE_EXPORTING_PACKAGES = [
    "__init__.py",
    # Re-exports every converter, see '.agents/adr/0001-converters-over-class-hierarchies.md'.
    "converters/__init__.py",
    "federation/__init__.py",
    "optimizer/__init__.py",
    "relay/__init__.py",
    "scalars/__init__.py",
    "subscriptions/__init__.py",
]

# Imports that break a rule on purpose: (importing module, imported module).
LISTED_EXCEPTIONS = {
    # modeltranslation changes which model fields go into the schema.
    # The module has no Undine imports and guards its optional import.
    ("db/meta.py", "integrations/modeltranslation.py"),
}


@dataclasses.dataclass(frozen=True, slots=True)
class ImportEdge:
    source: str
    """Path of the importing module, relative to 'undine/'."""

    target: str
    """Path of the imported module, relative to 'undine/'."""

    line: int
    name: str
    """The imported name as written in the import statement."""

    type_checking: bool
    """The import is inside an 'if TYPE_CHECKING:' block."""

    function_level: bool
    """The import is inside a function."""

    def describe(self) -> str:
        return f"undine/{self.source}:{self.line} imports '{self.name}'"


def find_modules() -> dict[str, str]:
    """Map the dotted name of every module in 'undine/' to its path relative to 'undine/'."""
    modules: dict[str, str] = {}
    for file in sorted(UNDINE_ROOT.rglob("*.py")):
        relative = file.relative_to(UNDINE_ROOT)
        parts = ["undine", *relative.with_suffix("").parts]
        if parts[-1] == "__init__":
            parts.pop()
        modules[".".join(parts)] = relative.as_posix()
    return modules


def layer_of(path: str) -> str | None:
    matches = [prefix for prefix in LAYER_ASSIGNMENTS if path == prefix or path.startswith(prefix)]
    if not matches:
        return None
    longest = max(matches, key=len)
    return LAYER_ASSIGNMENTS[longest]


def layer_index(path: str) -> int:
    layer = layer_of(path)
    assert layer is not None, path
    return LAYERS.index(layer)


def feature_package_of(path: str) -> str | None:
    return next((package for package in FEATURE_PACKAGES if path.startswith(package)), None)


def find_import_edges(modules: dict[str, str]) -> list[ImportEdge]:
    edges: list[ImportEdge] = []
    for module, path in modules.items():
        source = (UNDINE_ROOT / path).read_text(encoding="utf-8")
        tree = ast.parse(source)
        visitor = _ImportVisitor(module=module, path=path, modules=modules)
        visitor.visit(tree)
        edges.extend(visitor.edges)
    return edges


def find_cycles(edges: list[ImportEdge]) -> list[list[str]]:
    """Find import cycles between modules with Tarjan's strongly connected components algorithm."""
    graph: dict[str, set[str]] = {}
    for edge in edges:
        graph.setdefault(edge.source, set()).add(edge.target)
        graph.setdefault(edge.target, set())

    index_of: dict[str, int] = {}
    low_link: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def visit(node: str) -> None:
        index_of[node] = low_link[node] = len(index_of)
        stack.append(node)
        on_stack.add(node)

        for neighbor in sorted(graph[node]):
            if neighbor not in index_of:
                visit(neighbor)
                low_link[node] = min(low_link[node], low_link[neighbor])
            elif neighbor in on_stack:
                low_link[node] = min(low_link[node], index_of[neighbor])

        if low_link[node] != index_of[node]:
            return

        component: list[str] = []
        while True:
            member = stack.pop()
            on_stack.discard(member)
            component.append(member)
            if member == node:
                break

        if len(component) > 1 or node in graph[node]:
            cycles.append(sorted(component))

    for node in sorted(graph):
        if node not in index_of:
            visit(node)

    return cycles


def is_re_export_only(tree: ast.Module) -> bool:
    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(statement, ast.Assign) and _assigns_all(statement):
            continue
        return False
    return True


def has_re_exports(tree: ast.Module) -> bool:
    for statement in tree.body:
        if isinstance(statement, ast.ImportFrom) and statement.module == "__future__":
            continue
        return True
    return False


class _ImportVisitor(ast.NodeVisitor):
    def __init__(self, *, module: str, path: str, modules: dict[str, str]) -> None:
        self.module = module
        self.path = path
        self.modules = modules
        self.edges: list[ImportEdge] = []
        self.type_checking = False
        self.function_level = False

    def visit_If(self, node: ast.If) -> None:
        if not _is_type_checking(node.test):
            self.generic_visit(node)
            return

        previous = self.type_checking
        self.type_checking = True
        for statement in node.body:
            self.visit(statement)
        self.type_checking = previous

        for statement in node.orelse:
            self.visit(statement)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._add_edge(alias.name, name=alias.name, line=node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = self._resolve_base(node)
        if base is None:
            return

        for alias in node.names:
            submodule = f"{base}.{alias.name}"
            target = submodule if submodule in self.modules else base
            self._add_edge(target, name=f"{base}.{alias.name}", line=node.lineno)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        previous = self.function_level
        self.function_level = True
        self.generic_visit(node)
        self.function_level = previous

    def _resolve_base(self, node: ast.ImportFrom) -> str | None:
        if node.level == 0:
            return node.module

        package_parts = self.module.split(".")
        if not self.path.endswith("__init__.py"):
            package_parts.pop()
        if node.level > 1:
            package_parts = package_parts[: -(node.level - 1)]

        base = ".".join(package_parts)
        return f"{base}.{node.module}" if node.module else base

    def _add_edge(self, target_module: str, *, name: str, line: int) -> None:
        target = self.modules.get(target_module)
        if target is None:
            return

        edge = ImportEdge(
            source=self.path,
            target=target,
            line=line,
            name=name,
            type_checking=self.type_checking,
            function_level=self.function_level,
        )
        self.edges.append(edge)


def _is_type_checking(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    if isinstance(test, ast.Attribute):
        return test.attr == "TYPE_CHECKING"
    return False


def _assigns_all(statement: ast.Assign) -> bool:
    return any(isinstance(target, ast.Name) and target.id == "__all__" for target in statement.targets)
