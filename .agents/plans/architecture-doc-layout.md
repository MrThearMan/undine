# Architecture doc: target layout

The target layout of `undine/` for [architecture-doc.md](architecture-doc.md).
Paths are relative to `undine/`. A module that keeps its path and all its code is not listed.
"Its own code" means the code the module has today.

## Foundation

- `converters/refs.py`: from `dataclasses.py`: `TypeRef`, `MaybeManyOrNonNull`, `LazyLambda`
- `core/function_dispatcher.py`: from `dataclasses.py`: `DispatchImplementations`; all of `utils/function_dispatcher.py`
- `core/logging.py`: all of `utils/logging.py`
- `core/reflection.py`: from `dataclasses.py`: `RootAndInfoParams`; all of `utils/reflection.py`
- `core/registry.py`: all of `utils/registry.py`
- `core/text.py`: all of `utils/text.py`
- `db/constraints.py`: all of `utils/constraints.py`; from `utils/model_utils.py`: `convert_integrity_errors`
- `db/expressions.py`: from `utils/model_utils.py`: `SubqueryCount`, `determine_output_field`
- `db/full_text_search.py`: all of `utils/full_text_search.py` except `PostgresFTSExpressionResolver`
- `db/instances.py`: from `utils/model_utils.py`: `get_default_manager`, `get_instance_or_raise`, `get_instance_or_raise_async`, `get_instances_or_raise`, `get_instance_by_field_or_raise`, `get_instance_by_field_or_raise_async`, `get_pks_from_list_of_dicts`
- `db/meta.py`: from `utils/model_utils.py`: `generic_relations_for_generic_foreign_key`, `is_generic_foreign_key_nullable`, `generic_foreign_key_for_generic_relation`, `get_model`, `get_model_field`, `get_many_to_many_through_field`, `get_related_name`, `get_related_query_name`, `get_field_name`, `get_model_fields_for_graphql`, `is_to_one`, `is_to_many`, `is_generic_foreign_key`, `has_default`
- `db/model_fields.py`: all of `utils/model_fields.py`
- `db/prefetch_hack.py`: all of `optimizer/prefetch_hack.py`
- `federation/version.py`: from `federation/validation.py`: `validate_directive_min_version`; its own code
- `gql/document.py`: from `utils/graphql/utils.py`: `get_operation_definition`, `get_fragment_definitions`, `get_operation_type`, `is_atomic_mutation`
- `gql/error_unions.py`: all of `utils/graphql/error_unions.py`
- `gql/errors.py`: from `utils/graphql/utils.py`: `UNMASKED_ERROR_ATTRIBUTE`, `get_error_execution_result`, `should_mask_error`, `never_mask_error`, `graphql_error_path`, `graphql_errors_hook`, `mask_error`, `get_unmasked_error`, `located_validation_error`; from `utils/model_utils.py`: `get_validation_error_messages`
- `gql/fragment_arguments.py`: all of `utils/graphql/fragment_arguments.py`
- `gql/info.py`: from `utils/graphql/utils.py`: `get_arguments`, `get_queried_field_name`, `get_field_path_identifier`, `get_field_def`, `pre_evaluate_request_user`, `copy_info`
- `gql/redaction.py`: all of `utils/graphql/redaction.py`
- `gql/type_registry.py`: all of `utils/graphql/type_registry.py`
- `gql/types.py`: from `utils/graphql/utils.py`: `get_underlying_type`, `is_list_of_composite_type`, `is_typename_metafield`, `is_non_null_default_value`, `non_null`
- `gql/undine_extensions.py`: all of `utils/graphql/undine_extensions.py`
- `parsers/parse_annotations.py`: from `dataclasses.py`: `Parameter`; its own code
- `parsers/parse_relation_info.py`: from `dataclasses.py`: `RelInfo`; its own code

## Schema building blocks

- `directives.py`: its own code; from `utils/graphql/utils.py`: `check_directives`
- `federation/directives.py`: its own code; all of `federation/validation.py` except `validate_federation_types_have_keys`, `validate_directive_min_version`
- `filtering.py`: from `dataclasses.py`: `FilterResults`, `LookupRef`, `UnionFilterRef`; its own code; from `utils/model_utils.py`: `lookup_to_display_name`
- `mutation/counter.py`: all of `utils/mutation_counter.py`
- `mutation/mutation_type.py`: all of `mutation.py`
- `mutation/save.py`: from `dataclasses.py`: `BulkCreateKwargs`; from `utils/model_utils.py`: `get_save_update_fields`, `get_bulk_create_kwargs`, `get_bulk_create_update_fields`, `get_allowed_bulk_create_fields`, `set_forward_ids`, `use_save_signals`, `use_delete_signals`, `use_m2m_remove_signals`, `use_m2m_add_signals`
- `mutation/tree.py`: all of `utils/mutation_tree.py`
- `ordering.py`: from `dataclasses.py`: `OrderResults`; its own code
- `query.py`: from `dataclasses.py`: `LazyRelation`, `LazyGenericForeignKey`; its own code
- `relay/connection.py`: its own code; from `utils/graphql/utils.py`: `is_connection`, `is_edge`, `is_page_info`
- `relay/cursors.py`: its own code; from `utils/model_utils.py`: `get_db_features`
- `relay/node.py`: its own code; all of `relay/utils.py`; from `utils/graphql/utils.py`: `is_node_interface`
- `relay/pagination.py`: from `dataclasses.py`: `PaginationCut`, `PaginationPage`; its own code
- `scalars/validators.py`: all of `utils/validators.py`
- `subscriptions/brokers.py`: all of `brokers.py`
- `subscriptions/signals.py`: all of `subscriptions.py`; from `utils/model_utils.py`: `serialize_model_pk`, `serialize_model_instance`, `deserialize_model_instance`

## Resolution

- `optimizer/ast_walker.py`: from `dataclasses.py`: `AbstractSelections`; its own code; from `utils/graphql/utils.py`: `is_relation_id`, `should_skip_node`
- `resolvers/filter.py`: its own code; from `utils/full_text_search.py`: `PostgresFTSExpressionResolver`
- `resolvers/pre_mutation.py`: all of `utils/pre_mutation.py`
- `resolvers/query/union_query.py`: its own code; from `utils/model_utils.py`: `create_union_queryset`

## Operation

- `caching/document_cache.py`: all of `utils/lru_cache.py`
- `caching/request_cache.py`: from `dataclasses.py`: `CacheControlResults`; all of `utils/graphql/caching.py`
- `hooks.py`: its own code, except what moves out
- `validation/document.py`: from `execution.py`: `_hide_suggestions`, `_validate`, `UndineValidationContext`
- `validation/max_alias_count.py`: all of `utils/graphql/validation_rules/max_alias_count.py`
- `validation/max_complexity_rule.py`: all of `utils/graphql/validation_rules/max_complexity_rule.py`
- `validation/max_directive_count.py`: all of `utils/graphql/validation_rules/max_directive_count.py`
- `validation/max_list_nesting_depth.py`: all of `utils/graphql/validation_rules/max_list_nesting_depth.py`
- `validation/rules.py`: all of `utils/graphql/validation_rules/__init__.py`
- `visibility/checks.py`: all of `utils/visibility.py` except `apply_visibility`
- `visibility/introspection.py`: all of `utils/graphql/introspection.py`
- `visibility/validation_rule.py`: all of `utils/graphql/validation_rules/visibility_rule.py`

## Schema assembly

- `schema/create.py`: all of `schema.py`
- `schema/sdl_printer.py`: all of `utils/graphql/sdl_printer.py`
- `schema/visibility.py`: from `utils/visibility.py`: `apply_visibility`

## Runtime

- `execution.py`: its own code, except what moves out
- `hook_managers.py`: from `hooks.py`: `BUILTIN_LIFECYCLE_HOOKS`, `get_enabled_lifecycle_hooks`, `clear_enabled_lifecycle_hooks_cache`, `BaseLifecycleHookManager`, `OperationLifecycleHookManager`, `ParseLifecycleHookManager`, `ValidationLifecycleHookManager`, `ExecutionLifecycleHookManager`, `with_lifecycle_hooks_manager`, `with_operation_lifecycle_hooks_manager`, `with_parse_lifecycle_hooks_manager`, `with_validation_lifecycle_hooks_manager`, `with_execution_lifecycle_hooks_manager`, `with_lifecycle_hooks_manager_async`, `with_operation_lifecycle_hooks_manager_async`, `with_parse_lifecycle_hooks_manager_async`, `with_validation_lifecycle_hooks_manager_async`, `with_execution_lifecycle_hooks_manager_async`
- `http/graphiql.py`: all of `integrations/graphiql.py`
- `http/params.py`: from `dataclasses.py`: `GraphQLHttpParams`; all of `parsers/parse_graphql_params.py`
- `http/request.py`: all of `http/utils.py`
- `persisted_documents/hooks.py`: from `hooks.py`: `AutomaticPersistedQueriesHook`
- `persisted_documents/models.py`: its own code; all of `persisted_documents/utils.py` except `register_persisted_documents`, `parse_document_map`, `default_permission_callback`
- `persisted_documents/registration.py`: all of `persisted_documents/utils.py` except `to_document_id`
- `transport/incremental.py`: from `dataclasses.py`: `IncrementalDeliveryResponse`, `IncrementalDeliveryComplete`, `IncrementalDeliveryHeartbeat`; all of `utils/graphql/incremental.py`
- `transport/multipart_mixed.py`: from `dataclasses.py`: `MultipartMixedHttpResponse`, `MultipartMixedHttpComplete`, `MultipartMixedHttpHeartbeat`; all of `utils/graphql/multipart_mixed.py`
- `transport/sse/distinct_connections.py`: from `dataclasses.py`: `NextEventDC`, `CompletedEventDC`, `KeepAliveSignalDC`; all of `utils/graphql/server_sent_events/distinct_connections.py`
- `transport/sse/single_connection.py`: from `dataclasses.py`: `NextEventDataSC`, `NextEventSC`, `CompletedEventDataSC`, `CompletedEventSC`; all of `utils/graphql/server_sent_events/single_connection.py`
- `transport/websocket.py`: all of `utils/graphql/websocket.py`

## Edges

- `federation/schema.py`: its own code; from `federation/validation.py`: `validate_federation_types_have_keys`

## Wiring


## Layer assignments

- `converters/`: Foundation
- `core/`: Foundation
- `db/`: Foundation
- `exceptions.py`: Foundation
- `federation/version.py`: Foundation
- `gql/`: Foundation
- `integrations/modeltranslation.py`: Foundation
- `parsers/`: Foundation
- `settings.py`: Foundation
- `typing.py`: Foundation
- `calculation.py`: Schema building blocks
- `directives.py`: Schema building blocks
- `entrypoint.py`: Schema building blocks
- `federation/directives.py`: Schema building blocks
- `federation/federation_type.py`: Schema building blocks
- `federation/scalars.py`: Schema building blocks
- `filtering.py`: Schema building blocks
- `interface.py`: Schema building blocks
- `mutation/`: Schema building blocks
- `ordering.py`: Schema building blocks
- `pagination.py`: Schema building blocks
- `query.py`: Schema building blocks
- `relay/`: Schema building blocks
- `scalars/`: Schema building blocks
- `subscriptions/`: Schema building blocks
- `union.py`: Schema building blocks
- `dataloaders.py`: Resolution
- `optimizer/`: Resolution
- `resolvers/`: Resolution
- `caching/`: Operation
- `federation/tracing.py`: Operation
- `hooks.py`: Operation
- `validation/`: Operation
- `visibility/`: Operation
- `federation/entities.py`: Schema assembly
- `federation/service.py`: Schema assembly
- `schema/`: Schema assembly
- `execution.py`: Runtime
- `hook_managers.py`: Runtime
- `http/`: Runtime
- `persisted_documents/`: Runtime
- `transport/`: Runtime
- `federation/`: Edges
- `integrations/`: Edges
- `management/`: Edges
- `__init__.py`: Wiring
- `apps.py`: Wiring
- `converters/impl/`: Wiring

## Feature packages

- `federation/`
- `integrations/`
- `persisted_documents/`
