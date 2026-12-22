# Architecture doc

Undine has domain docs (`.agents/domain/`), one ADR and a coupling section in
`.agents/docs/code-style.md`. It has no doc that says which part of the library may depend on which,
and `undine/utils/` and `undine/dataclasses.py` collect code of every layer.

The result:

- `undine/` restructured into the layers below, with the target layout in
  [architecture-doc-layout.md](architecture-doc-layout.md).
- `.agents/docs/architecture.md`, written for agents.
- `tests/test_architecture.py`, a test that fails when an import breaks the rules below.

The test catches import violations for free. A reviewer then spends its effort on what a test
cannot see: logic in the wrong layer, a helper in the wrong module, and coupling that the
code style doc warns about.

The design was made with an interactive module map in `~/Downloads/undine-map/` (local to the user).
`node mapctl.mjs undine-map.html.storage.json report` prints the design. The layout file is generated
from it and is the source of truth for this plan.

## Layers

Bottom to top. A module may import from its own layer and from the layers below it.

| Layer | What belongs here |
|---|---|
| Foundation | Python, Django and graphql-core helpers. Knows no Undine schema class. `core/`, `db/`, `gql/`, `parsers/`, `converters/` (except `impl/`), `typing.py`, `exceptions.py`, `settings.py`. |
| Schema building blocks | Classes and values that users declare in a schema, and their direct support. QueryType, MutationType, Entrypoint, Directive, filtering, ordering, scalars, relay, pagination, subscriptions. |
| Resolution | Code that runs for each field against the building blocks: `resolvers/`, `optimizer/`, `dataloaders.py`. |
| Operation | Code that runs once per GraphQL operation: lifecycle hooks, document validation, caches, visibility for each request. |
| Schema assembly | Code that builds or changes the whole schema object: `schema/`. |
| Runtime | Execution, transports, HTTP and the Django apps that serve requests. |
| Edges | Entry points that nothing in the library imports: management commands, framework integrations, the federation facade. |
| Wiring | Code that binds the layers when the app loads: `apps.py`, `converters/impl/`, the public `undine/__init__.py`. |

The assignment of every path is in the layout file, section "Layer assignments".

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
   An internal package has no re-exports. `converters/__init__.py` re-exports every converter, by the design
   in `.agents/adr/0001-converters-over-class-hierarchies.md`.
6. One listed exception: `db/meta.py` imports `integrations/modeltranslation.py`.
   modeltranslation changes which model fields go into the schema. The module has no Undine imports
   and guards its optional import.
7. Third-party projects that bring in features are used only in `integrations/`.
   A library used as a tool, such as protobuf, can be used anywhere.
   Pillow is used in `scalars/validators.py`, because Django already integrates it through `ImageField`.
   `pytest_undine/` and `mypy_undine/` are top-level packages because of how they are loaded.

## Placement rubric

For `.agents/docs/architecture.md`, section "Where new code goes". Ask in this order.
Stop at the first clear answer.

1. **Owner.** If the code serves one concept (a user-facing class, a protocol, a Django app,
   an outside project), it goes next to that concept. If only one module uses it, it goes in that module.
2. **Outside project.** Rule 7 above.
3. **Layer, by what the code must know.** Pick the lowest layer from the table that matches.
4. **Imports must agree** with rules 1 to 3. If an import goes up, fix it in this order:
   1. Move the symbol to its owner.
   2. Invert the dependency with a registry, or an optional hook that the caller checks with `hasattr`.
   3. As a last option, a listed exception with its reason.
5. **Names.** Name a package by its concept. No `utils`, `helpers` or `common`, also not as a module name.
   A package has one layer, with two exceptions, whose files the test checks one by one:
   along a subpackage boundary where each subpackage has one layer (`converters/`), and feature packages.
6. **Split smell.** Split a module when its users are in many layers and its symbols serve unrelated
   concepts. Size alone is not a reason.
7. **Cost.** A change to an import path that the docs show is a breaking change.
   The PR gets the `breaking` label, and the release notes name the old and the new path.

## The work

The work is one refactor in one PR, with the `breaking` label. Its middle states do not need to pass
the test suite. The suite must pass at 100% coverage at the end.

To make the work resumable:

- Do the steps in order. Check a step's box in the same commit as its work.
- To resume, read the first unchecked step, and `git log` for the last commit.
- A step moves the code whose target in the layout file is in its packages, from wherever it is today.
  Code whose target package a later step creates moves in that later step.
  A source module is removed in the step that empties it.
- A step updates every import of what it moves in `undine/`, `tests/`, `docs/`, `example_project/`,
  `pytest_undine/` and `mypy_undine/`, and every import string in `undine/settings.py`.
  After a step, `uv run python manage.py check` passes, and `grep -rn` finds no import of a path
  that the step removed.

### Moves

- [x] **Root imports.** Replace the 84 `from undine import X` imports inside `undine/`
  with imports from the module that defines each name.
- [x] **`core/`.** From `utils/`: `reflection`, `text`, `registry`, `function_dispatcher`, `logging`.
- [x] **`gql/`.** From `utils/graphql/`: `utils.py` split into `types`, `info`, `document` and `errors`,
  and `type_registry`, `undine_extensions`, `fragment_arguments`, `redaction`, `error_unions`.
- [x] **`db/`.** `utils/model_utils.py` split into `instances`, `meta` and `expressions`, and
  `constraints`, `model_fields`, `full_text_search`, `optimizer/prefetch_hack.py`.
- [x] **`converters/refs.py`.** `TypeRef`, `LazyLambda` and `MaybeManyOrNonNull` from `dataclasses.py`.
- [x] **`mutation/`.** `mutation.py` becomes `mutation/mutation_type.py`, with `tree`, `counter` and `save`.
  `utils/pre_mutation.py` goes to `resolvers/pre_mutation.py`.
- [x] **`relay/` and `scalars/`.** `relay/utils.py` goes to `relay/node.py`.
  `utils/validators.py` goes to `scalars/validators.py`.
- [x] **`subscriptions/`.** `subscriptions.py` becomes `subscriptions/signals.py`, and `brokers.py` becomes
  `subscriptions/brokers.py`. `subscriptions/__init__.py` re-exports the user-facing classes,
  because the docs import from `undine.subscriptions`.
- [x] **`caching/`, `validation/` and `visibility/`.** From `utils/`: `lru_cache`, `graphql/caching`,
  `graphql/validation_rules/`, `visibility`, `graphql/introspection`. Document validation moves from
  `execution.py` to `validation/document.py`. `visibility/__init__.py` and `validation/__init__.py` have no code.
- [x] **`schema/`.** `schema.py` becomes `schema/create.py`, with `sdl_printer` and `apply_visibility`
  in `schema/visibility.py`.
- [x] **`hook_managers.py`.** The hook list, the enabled-hooks cache and the managers move out of `hooks.py`.
- [x] **`http/`, `transport/` and `persisted_documents/`.** `parsers/parse_graphql_params.py` becomes
  `http/params.py`, `http/utils.py` becomes `http/request.py`, `integrations/graphiql.py` becomes
  `http/graphiql.py`, and the transports in `utils/graphql/` go to `transport/`.
  `persisted_documents/utils.py` becomes `registration.py`, and `AutomaticPersistedQueriesHook` goes to
  `persisted_documents/hooks.py`.
- [x] **`federation/`.** `federation/validation.py` is split between `directives.py`, `schema.py` and `version.py`.
- [x] **Leftovers.** `undine/utils/` and `undine/dataclasses.py` are empty and removed.
  Compare the code with the layout file, and move what is missing.

### Re-exports

- [x] Remove all re-exports from `parsers/`, `resolvers/`, `resolvers/query/` and `transport/sse/`.
- [x] Remove `GraphQLList`, `GraphQLNonNull`, `GraphQLString`, `GraphQLInt`, `GraphQLFloat`, `GraphQLBoolean`
  and `GraphQLID` from `scalars/__init__.py`.
- [x] Remove `NodeIDField`, `encode_base64` and `decode_base64` from `relay/__init__.py`.

### Inversions

- [x] **Lifecycle hooks.** The runtime creates the hooks and gives them to `LifecycleHookContext`, so
  `LifecycleHookContext.__post_init__` does not call `get_enabled_lifecycle_hooks`.
  The `setting_changed` connect moves to `hook_managers.py` with the cache clear function.
- [x] **Persisted documents.** The app adds `AutomaticPersistedQueriesHook` to the hook list, and gives
  `GraphQLRequestParamsParser` its document lookup function, both in `AppConfig.ready()`.
  Turning on `AUTOMATIC_PERSISTED_QUERIES` or `PERSISTED_DOCUMENTS_ONLY` without the app installed raises a clear error.
- [x] **Visibility overrides.** A `default_implementation` decorator in `core/reflection.py` marks the library
  default of `__is_visible__` on each base class. One `is_overridden(method)` function replaces the 18
  `is_default_*_is_visible` and `has_*_visibility_override` functions.
- [x] **Resolvable federation types.** `KeyDirective` gets a `__resolvable_key__` property, and `FederationType`
  gets an `__is_resolvable__` classmethod that checks it without importing `KeyDirective`.
  The SDL printer calls `__is_resolvable__`. `find_resolvable_federation_types` and `find_resolvable_entities`
  use `__resolvable_key__` too.
- [x] **Cache rules.** `CacheRulesDirective` does not import `Entrypoint`. The object a directive connects to
  can define an optional hook that gives the default cache time, and the directive checks it with `hasattr`.

### Test and doc

- [x] **`tests/test_architecture.py`.** It parses `undine/` with `ast` and checks rules 1 to 6.
  - The layer table and the feature packages are data in the test, from the layout file.
  - The listed exception is in the test with its reason as a comment.
  - It reports each violation with file, line and the imported name.
  - Use only the standard library. Follow `.agents/docs/testing.md`.
- [x] **Suite.** The full suite passes, `just coverage` shows 100%, and `just nox-parallel` passes.
- [x] **`.agents/docs/architecture.md`.** Follow the style of the other docs: short sentences, no history.
  - One section per layer: what belongs there, and what does not.
  - "Rules": the rules above, and the listed exception with its reason.
  - "Where new code goes": the placement rubric.
  - Link to the converters ADR and to the coupling section of the code style doc. Do not copy their content.
  - Add it to "Detailed guides" in `AGENTS.md` and to the list in `.agents/skills/undine-implement/SKILL.md`.

## Breaking changes

These paths are in the docs, so each is a breaking change:

- `undine.utils.model_utils.SubqueryCount` is `undine.db.expressions.SubqueryCount`.
- `undine.utils.model_utils.get_model_field` is `undine.db.meta.get_model_field`.
- `undine.utils.graphql.type_registry.get_or_create_graphql_object_type` is
  `undine.gql.type_registry.get_or_create_graphql_object_type`.
- `undine.utils.graphql.websocket.WebSocketRequest` is `undine.transport.websocket.WebSocketRequest`.
- `undine.hooks.AutomaticPersistedQueriesHook` is `undine.persisted_documents.hooks.AutomaticPersistedQueriesHook`.
- The default import strings of these settings change with their modules: `ERROR_MASKING_PREDICATE`
  (and `never_mask_error`), `PERSISTED_DOCUMENTS_PERMISSION_CALLBACK`, `SUBSCRIPTION_BROKER_CLASS`,
  `WEBSOCKET_CONNECTION_INIT_HOOK`, `WEBSOCKET_PING_HOOK`, `WEBSOCKET_PONG_HOOK`,
  `VISIBILITY_CACHE_EXTRA_CONTEXT` and `SDL_PRINTER`.
- The re-exports removed from `scalars/__init__.py` and `relay/__init__.py`.

## Done when

- `undine/` matches the layout file. `undine/utils/` and `undine/dataclasses.py` do not exist.
- `tests/test_architecture.py` passes, and fails when you add a forbidden import by hand.
- Coverage stays at 100%.
- `.agents/docs/architecture.md` exists and is linked from `AGENTS.md` and the undine-implement skill.

## Corrections found during implementation

_Added during implementation. The steps above are the original plan._

- **Renamed private functions.** `_validate` and `_hide_suggestions` moved from `execution.py` to
  `validation/document.py` as `validate_graphql_document` and `should_hide_suggestions`.
  Other modules import them, and ruff forbids imports of private names (PLC2701).
  `validate_document` was already a name in `persisted_documents/validators.py`.
- **Lifecycle hooks inversion done with `hook_managers.py`.** Moving the managers out of `hooks.py`
  before the inversion makes `hooks.py` and `hook_managers.py` import each other.
  `hook_managers.create_lifecycle_hook_context()` now creates the context and its enabled hooks.
- **Persisted documents inversion done with its move.** The moved hook imports the model at module level,
  so the app must add the hook in `ready()`. New pieces: `hook_managers.register_lifecycle_hook()`,
  `GraphQLRequestParamsParser.document_lookup` and `document_lookup_async`, the lookup functions in
  `persisted_documents/models.py`, and `PersistedDocumentsNotInstalledError`, raised by `UndineConfig.ready()`.
- **`transport/sse/` re-exports** were removed in the `transport/` move, not in the re-exports step.
- **`check_directives` placement.** The built-in directives in `directives.py` call it while the module loads,
  so it is defined above them, not at the end of the module.
- **`is_relation_id`** returns `TypeGuard[ForeignKey]`. Its old `TypeGuard[Field]` named `undine.query.Field`,
  which clashed with Django's `Field` in `optimizer/ast_walker.py` and was not what the function checks.
- **Test location.** The test is `tests/test_architecture/test_architecture.py`, with its data and helpers
  in `tests/test_architecture/helpers.py`, because the testing guide puts test helpers in a `helpers.py`.
- **More breaking changes** than the list above:
  - `undine.schema.create_schema` is `undine.schema.create.create_schema`. `undine/schema/__init__.py` is empty.
    The docs now show `undine.create_schema`.
  - `undine.parsers.GraphQLRequestParamsParser` is `undine.http.params.GraphQLRequestParamsParser`.
  - `undine.dataclasses` is gone. Its classes are next to their users, for example
    `undine.dataclasses.GraphQLHttpParams` is `undine.http.params.GraphQLHttpParams`.
  - `repr()` of `Input` shows `undine.mutation.mutation_type.Input`.
