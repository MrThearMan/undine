# Tests layout mirrors `undine/`

## Goal

A test for `undine/<package>/<module>.py` is in `tests/test_<package>/test_<module>.py`.
A reader finds the tests for a module from its path alone.

## Rules

1. A test file for one module mirrors the module path, with `test_` before each part.
2. A module can have a test directory instead of a test file, for example `tests/test_query/` for `undine/query.py`.
   Each file in that directory tests one part of the module.
3. Feature directories that test behavior across many modules stay as they are.
   These are `test_end_to_end/`, `test_optimizer/`, `test_federation/compatibility/`, `test_mypy/` and `test_architecture/`.
4. A test of a module outside `undine/` stays at the root. `test_testing_client.py` tests `pytest_undine`.
5. A file that tests many modules is split. Each test goes to the file of the module it calls.
6. Helpers move with the tests that use them, into a `helpers.py` in the same directory.
7. Every new directory gets an empty `__init__.py`.
8. A module with no tests gets no empty test file.

## Moves

Moves of whole files use `git mv` so that `git log --follow` works.

| From | To |
|---|---|
| `test_utils/test_constraints.py` | `test_db/test_constraints.py` |
| `test_utils/test_full_text_search.py` | `test_db/test_full_text_search.py` |
| `test_utils/test_model_fields.py` | `test_db/test_model_fields.py` |
| `test_utils/test_function_dispatcher.py` | `test_core/test_function_dispatcher.py` |
| `test_utils/test_reflection.py` | `test_core/test_reflection.py` |
| `test_utils/test_registry.py` | `test_core/test_registry.py` |
| `test_utils/test_text.py` | `test_core/test_text.py` |
| `test_utils/test_mutation_tree.py` | `test_mutation/test_tree.py` |
| `test_utils/test_pre_mutation.py` | `test_resolvers/test_pre_mutation.py` |
| `test_utils/test_graphql/test_caching.py` | `test_caching/test_request_cache.py` |
| `test_utils/test_graphql/test_error_unions.py` | `test_gql/test_error_unions.py` |
| `test_utils/test_graphql/test_fragment_arguments.py` | `test_gql/test_fragment_arguments.py` |
| `test_utils/test_graphql/test_redaction.py` | `test_gql/test_redaction.py` |
| `test_utils/test_graphql/test_type_registry.py` | `test_gql/test_type_registry.py` |
| `test_utils/test_graphql/test_undine_extensions.py` | `test_gql/test_undine_extensions.py` |
| `test_utils/test_graphql/test_incremental.py` | `test_transport/test_incremental.py` |
| `test_utils/test_graphql/test_multipart_mixed.py` | `test_transport/test_multipart_mixed.py` |
| `test_utils/test_graphql/test_websockets.py` | `test_transport/test_websocket.py` |
| `test_utils/test_graphql/test_sdl_printer.py` | `test_schema/test_sdl_printer.py` |
| `test_utils/test_graphql/test_introspection/test_introspection_utils.py` | `test_visibility/test_introspection.py` |
| `test_utils/test_graphql/test_introspection/helpers.py` | `test_visibility/helpers.py` |
| `test_utils/test_graphql/test_validation_rules/test_max_aliases_count.py` | `test_validation/test_max_alias_count.py` |
| `test_utils/test_graphql/test_validation_rules/test_max_complexity_rule.py` | `test_validation/test_max_complexity_rule.py` |
| `test_utils/test_graphql/test_validation_rules/test_max_directive_count.py` | `test_validation/test_max_directive_count.py` |
| `test_utils/test_graphql/test_validation_rules/test_max_list_nesting_depth.py` | `test_validation/test_max_list_nesting_depth.py` |
| `test_utils/test_graphql/test_validation_rules/helpers.py` | `test_validation/helpers.py` |
| `test_utils/test_graphql/test_validation_rules/test_one_of_input_object.py` | `test_validation/test_rules.py` |
| `test_utils/test_graphql/test_validation_rules/test_visibility_rule.py` | `test_visibility/test_validation_rule.py` |
| `test_schema/test_create_schema.py` | `test_schema/test_create.py` |
| `test_schema/test_excecution.py` | `test_execution.py` |
| `test_parsers/test_parse_graphql_params.py` | `test_http/test_params.py` |
| `test_persisted_documents/test_utils.py` | `test_persisted_documents/test_registration.py` |
| `test_brokers.py` | `test_subscriptions/test_brokers.py` |
| `test_subscriptions.py` | `test_subscriptions/test_signals.py` |
| `test_keyset_pagination.py` | `test_relay/test_pagination.py` |

`test_introspection_visibility.py` is appended to `test_visibility/test_introspection.py`.
`test_schema/test_validation.py` has one test of `create_schema`. It is appended to `test_schema/test_create.py`.

## Splits

Each test goes to the file of the module whose code it calls.
A moved test goes after the target tests with the same name prefix, or at the end of the file.

- **`test_utils/test_model_utils.py`**
  - `undine.db.meta` tests to `test_db/test_meta.py`.
  - `undine.db.instances` tests to `test_db/test_instances.py`.
  - `undine.db.expressions` tests to `test_db/test_expressions.py`.
  - `undine.db.constraints` tests to `test_db/test_constraints.py`.
  - `undine.mutation.save` tests to `test_mutation/test_save.py`.
  - `undine.filtering` tests to `test_filtering/test_filterset.py`.
  - `undine.gql.errors` tests to `test_gql/test_errors.py`.
  - `undine.resolvers.query.union_query` tests to `test_resolvers/test_query/test_union_query.py`.
  - `undine.relay.cursors` tests to `test_relay/test_cursors.py`.
- **`test_utils/test_graphql/test_utils.py`**
  - `undine.gql.errors`, `undine.gql.document`, `undine.gql.types` and `undine.gql.info` tests to `test_gql/test_<module>.py`.
  - `undine.optimizer.ast_walker` tests to `test_optimizer/test_ast_walker.py`.
  - `undine.relay.connection` tests to `test_relay/test_connection.py`.
  - `undine.relay.node` tests to `test_relay/test_node.py`.
  - `undine.directives` tests to `test_directives.py`.
- **`test_utils/test_graphql/test_server_sent_events.py`**
  - Tests to `test_transport/test_sse/test_single_connection.py` and `test_transport/test_sse/test_distinct_connections.py`.
- **`test_utils/test_visibility.py`**
  - `undine.visibility.checks` tests to `test_visibility/test_checks.py`.
  - `is_overridden` tests to `test_core/test_reflection.py`.
  - `undine.schema.visibility` tests to `test_schema/test_visibility.py`.
  - `VisibilityCacheHook` and `RequestCacheHook` tests to `test_hooks.py`.
  - The did-you-mean test to `test_validation/test_document.py`.
- **`test_dataclasses.py`**
  - Transport tests to the matching `test_transport/` file.
  - `undine.mutation.save` tests to `test_mutation/test_save.py`.
  - `undine.caching.request_cache` tests to `test_caching/test_request_cache.py`.
  - `undine.query` tests to `test_query/test_query_type.py`.
- **`test_relay.py`**
  - Base64, global ID and `NodeIDField` tests to `test_relay/test_node.py`.
  - `Connection` tests to `test_relay/test_connection.py`.
- **`test_hooks.py`**
  - `undine.persisted_documents.hooks` tests to `test_persisted_documents/test_hooks.py`.
  - `register_lifecycle_hook` and `create_lifecycle_hook_context` tests to `test_hook_managers.py`.
- **`test_execution.py`** (after the move)
  - `undine.validation.document` tests to `test_validation/test_document.py`.
- **`test_subscriptions/test_signals.py`** (after the move)
  - The `test_function_subscription__*` tests to `test_resolvers/test_subscription.py`.

A script does the splits. It moves each test function with its decorators and comments.
It copies the imports and module-level fixtures that the test uses. `ruff --fix` then removes unused imports.

## Directories that stay

`test_end_to_end/`, `test_optimizer/test_queries/`, `test_optimizer/test_mutations/`, `test_converters/`,
`test_scalars/`, `test_federation/`, `test_integrations/`, `test_management/`, `test_mypy/`,
`test_architecture/`, `factories/`, `test_entrypoint/`, `test_query/`, `test_filtering/`, `test_ordering/`,
`test_mutation/test_mutation_type.py`, `test_mutation/test_input.py`, `test_mutation/test_get_inputs.py`,
`test_http/`, `test_parsers/` (without `test_parse_graphql_params.py`), `test_persisted_documents/test_end_to_end.py`,
and the root files `test_apps.py`, `test_calculation.py`, `test_dataloaders.py`, `test_directives.py`,
`test_exceptions.py`, `test_interface.py`, `test_pagination.py`, `test_typing.py`, `test_union.py`, `test_testing_client.py`.

`test_utils/`, `test_dataclasses.py` and `test_relay.py` are deleted when empty.

## Other files

- [x] **`.github/labeler.yml`.** Point every `undine/` and `tests/` path at the new paths.
- [x] **`ruff.toml`.** Check the per-file ignores still name existing paths.
- [x] **`.agents/docs/testing.md`.** Add rules 1 to 8 under "Structure".

## Steps

- [x] Record the collected test IDs with `pytest --collect-only -q` before the change.
- [x] Do the moves.
- [x] Do the splits.
- [x] Update the other files.
- [x] Run `just lint`, `just mypy` and `just coverage`.

## Done when

- The set of test function names is the same as before, and the count is 4931.
- `just coverage` shows 100%.
- `just lint` and `just mypy` pass.
- `tests/test_utils/` does not exist.
