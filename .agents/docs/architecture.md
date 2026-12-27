# Architecture

`undine/` is built in layers. A module may import from its own layer and from the layers below it.

[`tests/test_architecture/helpers.py`](../../tests/test_architecture/helpers.py) has the lists that the rules use:

- `LAYERS`: the layers, bottom to top.
- `LAYER_ASSIGNMENTS`: the layer of every path.
- `FEATURE_PACKAGES`: the feature packages (rule 3).
- `RE_EXPORTING_PACKAGES`: the packages whose `__init__.py` re-exports (rule 5).
- `LISTED_EXCEPTIONS`: the imports that break a rule on purpose, each with its reason (rule 6).

[`tests/test_architecture/test_architecture.py`](../../tests/test_architecture/test_architecture.py) checks rules 1 to 6.
A reviewer checks what the test cannot see: logic in the wrong layer, a helper in the wrong module,
and coupling that [code style](code-style.md#appropriate-coupling) warns about.

## Layers

Bottom to top.

### Foundation

Helpers for Python, Django and graphql-core, and the library-wide types, exceptions and settings.

Foundation knows no Undine schema class. Code that must know a query type, a field or another building block goes higher.

### Schema building blocks

Classes and values that users declare in a schema, and their direct support:
query types, mutation types, entrypoints, directives, filtering, ordering, scalars, relay, pagination and subscriptions.

Code that runs for each field during a request is Resolution, not a building block.

### Resolution

Code that runs for each field against the building blocks: resolvers, the query optimizer and data loaders.

Code that runs once per operation is Operation.

### Operation

Code that runs once per GraphQL operation: lifecycle hooks, document validation, caches,
and visibility for each request.

Code that builds the whole schema is Schema assembly.

### Schema assembly

Code that builds or changes the whole schema object.

### Runtime

Execution, transports, HTTP, and the Django apps that serve requests.

### Edges

Entry points that nothing in the library imports: management commands, framework integrations,
and the federation facade.

### Wiring

Code that binds the layers when the app loads: the app config, the converter implementations,
and the public `undine/__init__.py`.

## Rules

1. Runtime imports and function-level imports go to the same layer or lower.
   Imports under `if TYPE_CHECKING:` are free.
2. No import cycles, also not between modules of the same layer.
3. A feature package adds a feature on top of the core concepts.
   Each file is in the layer of the core concept it extends.
   Only the package itself and Wiring may import a feature package.
4. Library code does not import from the package root (`from undine import X`).
   It imports from the module that defines the name.
5. `__init__.py` only re-exports. A package re-exports only its user-facing API, the names that the docs show.
   An internal package has an empty `__init__.py`.
6. An import that breaks a rule on purpose is a listed exception, with its reason next to it.
7. Third-party projects that bring in features are used only in the integrations package.
   A library used as a tool, such as protobuf, can be used anywhere.
   Pillow can be used for image validation, because Django already integrates it through `ImageField`.
   `pytest_undine/` and `mypy_undine/` are top-level packages because of how they are loaded.

## Where new code goes

Ask in this order. Stop at the first clear answer.

1. **Owner.** If the code serves one concept (a user-facing class, a protocol, a Django app,
   an outside project), it goes next to that concept. If only one module uses it, it goes in that module.
2. **Outside project.** Rule 7.
3. **Layer, by what the code must know.** Pick the lowest layer that matches.
4. **Imports must agree** with rules 1 to 3. If an import goes up, fix it in this order:
   1. Move the symbol to its owner.
   2. Invert the dependency with a registry, or an optional hook that the caller checks with `hasattr`.
   3. As a last option, a listed exception (rule 6).
5. **Names.** Name a package by its concept.
   Generic names such as `utils`, `helpers` and `common` tell nothing about the concept, so use none of them,
   also not as a module name.
   A package has one layer, with two exceptions, whose files the test checks one by one:
   along a subpackage boundary where each subpackage has one layer, and feature packages.
6. **Split smell.** Split a module when its users are in many layers and its symbols serve unrelated concepts.
   Size alone is not a reason.
7. **Cost.** A change to an import path that the docs show is a breaking change.
   The PR gets the `breaking` label, and the release notes name the old and the new path.

When you add a module, add its path to `LAYER_ASSIGNMENTS` if no existing path covers it.
