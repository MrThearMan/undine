# Architecture

`undine/` is built in layers. A module may import from its own layer and from the layers below it.

The layer of every path is in `LAYER_ASSIGNMENTS` in [`tests/test_architecture/helpers.py`](../../tests/test_architecture/helpers.py).
[`tests/test_architecture/test_architecture.py`](../../tests/test_architecture/test_architecture.py) checks rules 1 to 6.
A reviewer checks what the test cannot see: logic in the wrong layer, a helper in the wrong module,
and coupling that [code style](code-style.md#appropriate-coupling) warns about.

## Layers

Bottom to top.

### Foundation

Helpers for Python, Django and graphql-core: `core/`, `db/`, `gql/`, `parsers/`, `converters/` (except `impl/`),
`typing.py`, `exceptions.py` and `settings.py`.

Foundation knows no Undine schema class. Code that must know `QueryType`, `Field` or another building block goes higher.

### Schema building blocks

Classes and values that users declare in a schema, and their direct support:
`QueryType`, `MutationType`, `Entrypoint`, `Directive`, filtering, ordering, scalars, relay, pagination and subscriptions.

Code that runs for each field during a request is Resolution, not a building block.

### Resolution

Code that runs for each field against the building blocks: `resolvers/`, `optimizer/` and `dataloaders.py`.

Code that runs once per operation is Operation.

### Operation

Code that runs once per GraphQL operation: lifecycle hooks, document validation, caches,
and visibility for each request. Packages: `caching/`, `validation/`, `visibility/`, and `hooks.py`.

Code that builds the whole schema is Schema assembly.

### Schema assembly

Code that builds or changes the whole schema object: `schema/`.

### Runtime

Execution, transports, HTTP, and the Django apps that serve requests:
`execution.py`, `hook_managers.py`, `http/`, `transport/` and `persisted_documents/`.

### Edges

Entry points that nothing in the library imports: management commands, framework integrations,
and the federation facade.

### Wiring

Code that binds the layers when the app loads: `apps.py`, `converters/impl/` and the public `undine/__init__.py`.

## Rules

1. Runtime imports and function-level imports go to the same layer or lower.
   Imports under `if TYPE_CHECKING:` are free.
2. No import cycles, also not between modules of the same layer.
3. Feature packages: `federation/`, `integrations/` and `persisted_documents/`.
   Each file is in the layer of the core concept it extends.
   Only the package itself and Wiring may import a feature package.
4. Library code does not import from the package root (`from undine import X`).
   It imports from the module that defines the name.
5. `__init__.py` only re-exports. A package re-exports only its user-facing API, the names that the docs show.
   An internal package has an empty `__init__.py`. `converters/__init__.py` re-exports every converter,
   by the design in [the converters ADR](../adr/0001-converters-over-class-hierarchies.md).
6. One listed exception: `db/meta.py` imports `integrations/modeltranslation.py`.
   modeltranslation changes which model fields go into the schema.
   The module has no Undine imports and guards its optional import.
7. Third-party projects that bring in features are used only in `integrations/`.
   A library used as a tool, such as protobuf, can be used anywhere.
   Pillow is used in `scalars/validators.py`, because Django already integrates it through `ImageField`.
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
   3. As a last option, a listed exception with its reason, in the test and in rule 6.
5. **Names.** Name a package by its concept: `db`, `gql`, `transport`.
   Generic names such as `utils`, `helpers` and `common` tell nothing about the concept, so use none of them,
   also not as a module name.
   A package has one layer, with two exceptions, whose files the test checks one by one:
   along a subpackage boundary where each subpackage has one layer (`converters/`), and feature packages.
6. **Split smell.** Split a module when its users are in many layers and its symbols serve unrelated concepts.
   Size alone is not a reason.
7. **Cost.** A change to an import path that the docs show is a breaking change.
   The PR gets the `breaking` label, and the release notes name the old and the new path.

When you add a module, add its path to `LAYER_ASSIGNMENTS` if no existing path covers it.
