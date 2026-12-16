# Public API

Undine does not use the "underscore means private" rule. Users can import almost any module.
So the name of a module does not tell whether it is public. This doc does.
It has two levels: **public** and **internal**. A change to public API gets a strict review.

## Public

### Python names

- `undine`: the root exports in `undine/__init__.py`.
- `undine.federation`: the whole module.
- `undine.relay`: the exports in `undine/relay/__init__.py`.
- `undine.pagination`: the exports in `__all__`.
- `undine.subscriptions`: the exports in `__all__`.
- `undine.scalars`: `ScalarType`, every custom scalar type (`GraphQLAny` to `GraphQLUUID`),
  and every scalar entity (`datetime_scalar`, `uuid_scalar` and the others in `undine/scalars/*.py`).
  The graphql-core built-ins that `undine/scalars/__init__.py` re-exports belong to graphql-core.
- `undine.exceptions`: `GraphQLPermissionError`, `GraphQLValidationError`, `EmptyFilterResult`, `GraphQLErrorGroup`.
- `undine.hooks`: `LifecycleHook`, `LifecycleHookContext`, `HookPriority`.
  For `LifecycleHook`, the methods that subclasses override are part of the contract.
- `undine.optimizer.OptimizationData` and `undine.optimizer.optimize_sync`.
- `undine.typing`: `DjangoRequestProtocol`, `DjangoExpression`, `Lambda`, and the values of `UndineErrorCodes`.
- `undine.converters.convert_to_graphql_type` and its `.register` extension point.
- `undine.integrations.channels`: `get_websocket_enabled_app`, `get_sse_enabled_app`, `get_websocket_and_sse_enabled_app`.

### Hooks that users override

- Dunder methods: `__permissions__`, `__is_visible__`, `__validate__`, `__mutate__`, `__bulk_mutate__`,
  `__filter_queryset__`, `__after__`, `__optimize__`, `__resolve_reference__`, `__get_queryset__`,
  and on `MutationType` also `__query_type__` and `__output_type__`.
- Decorators on members: `.permissions`, `.visible`, `.resolve`, `.validate`, `.aliases`, `.optimize`,
  `.register`, `.mark`, `.serialize`, `.parse`, `.convert`.
- The other dunder methods are internal. They wire classes together:
  `__connect__`, `__connected__`, `__build__`, `__add_to_query_type__`, `__add_to_interface_type__`,
  `__add_to_union_type__`, `__input_type__`, `__input_fields__`, `__output_fields__`,
  `__output_type__` (except on `MutationType`), `__convert_input__`, `__enum_type__`, `__enum_values__`,
  `__directive__`, `__interface__`, `__concrete_implementations__`, `__register_as_implementation__`,
  `__union_type__`, `__resolve_type__`.

### Generated schema

The shape of the schema that Undine generates. [Schema shape](schema-shape.md) lists what decides it,
the code that looks internal but changes it, and how to check a change.

### Settings

Every setting in `undine/settings.py`, reviewed by its kind. See "Review settings" below.

The defaults that are import strings to Undine code are public too. The import path is part of the contract,
because a user setting can point at it. The rest of the contract depends on the target:

- Classes that users subclass (`UndineExecutor`, `QueryOptimizer`, `SDLPrinter`, `RSTDocstringParser`,
  `InMemorySubscriptionBroker`): the methods that Undine calls and that subclasses override.
- Functions that users replace (`should_mask_error`, `redacted_variables` and the like): the signature and the meaning of the return value.
- No-op functions (`no_op_span_callback`, `pong_hook`, `default_permission_callback`): the signature.
  For `default_permission_callback`, "raise `GraphQLError` to deny" is part of it.
- `example_schema`: an example only, no contract.

The documented alternatives (`never_mask_error`, `report_all_errors`, `no_traced_variables`,
`never_skip_field_spans`, `PlainDocstringParser`) are public by import path and signature.

### Wire behavior

- HTTP: the routes in `undine/http/urls.py` and `undine/persisted_documents/urls.py`,
  status codes, content types, and the error format.
- Undine implements GraphQL over HTTP, GraphQL over WebSocket and GraphQL over SSE.
  Judge a change against the standard, not against the old behavior.
  A change toward the standard is correct, even when it breaks. A change away from it is `must fix`.

### Tooling

- `mypy_undine`: the plugin name that users enable, and the types that users see. The internals can change freely.
- `pytest_undine`: the fixtures `graphql`, `graphql_async` and `undine_settings`, and the client API they return.
  The internals can change freely.
- Management commands: `print_schema`, `check_schema_changes`, `generate_mutation_input_types`, their names and flags.
- The persisted documents model and its migrations.

## Internal

Everything not listed under "Public".

## What counts as breaking

- A removed or renamed name.
- A breaking signature change (see "Signature changes").
- A changed default value of a parameter or a setting.
- A changed schema shape (see [Schema shape](schema-shape.md)).
- Changed wire behavior.
- A changed error code or error message that users can match on.

### Signature changes

The rules depend on who calls the callable:

- **Called**: users call it. Most public functions and methods.
- **Overridden**: Undine calls it, and users supply their own version. These are the hooks that users override,
  the methods that subclasses of replaceable classes override, and the functions that users replace through settings.

| Change | Called | Overridden |
|---|---|---|
| New keyword-only parameter with a default | safe | breaking |
| New positional parameter with a default, at the end | safe | breaking |
| New positional parameter before others | breaking | breaking |
| New required parameter | breaking | breaking |
| Removed parameter | breaking | breaking |
| Renamed parameter | breaking, unless positional-only | breaking |
| Reordered positional parameters | breaking | breaking |
| Positional-or-keyword to keyword-only | breaking | safe |
| Positional-or-keyword to positional-only | breaking | safe |
| Keyword-only or positional-only to positional-or-keyword | safe | breaking |
| Required to optional | safe | breaking |
| Changed default value | breaking | safe |
| New `*args` or `**kwargs` | safe | breaking |
| Wider parameter type | safe | breaking |
| Narrower parameter type | breaking | safe |
| Narrower return type | safe | breaking |
| Wider return type | breaking | safe |
| New key in a class keyword `TypedDict` | safe | does not apply |
| Removed key in a class keyword `TypedDict` | breaking | does not apply |

For an overridden callable, a new parameter breaks every existing override, because Undine passes it.

## Review by level

- **Public**: a breaking change is a `must fix` finding, unless the issue asks for the break.
  First look for a non-breaking option: a new parameter with the old default, a new name with the old one kept, or a setting.
- **Internal**: a removed or renamed name, or a changed signature, is a `nit`.
  The pull request description must list it, because users can import it.

## Review settings

Rate a changed default by the kind of the setting.

- **Strict kinds.** A changed default is `must fix`. It changes behavior silently or weakens security.
  - Schema shape: `AUTOGENERATION`, `CAMEL_CASE_SCHEMA_FIELDS`, `DOCSTRING_PARSER`, `ENABLE_CLASS_ATTRIBUTE_DOCSTRINGS`,
    `MUTATION_INPUT_DATA_KEY`, `QUERY_TYPE_FILTER_INPUT_KEY`, `QUERY_TYPE_ORDER_INPUT_KEY`, `TOTAL_COUNT_PARAM_NAME`,
    `MODELTRANSLATION_INCLUDE_TRANSLATABLE`, `MODELTRANSLATION_INCLUDE_TRANSLATIONS`,
    `EXPERIMENTAL_DISABLE_ERROR_PROPAGATION`, `FEDERATION_VERSION`, `RESOLVER_ROOT_PARAM_NAME`.
  - Result semantics: `MUTATION_FULL_CLEAN`, `EMPTY_VALUES`, `PAGINATION_PAGE_SIZE`, `LIST_ENTRYPOINT_LIMIT`, `ROOT_VALUE`.
  - Security limits, in both directions: `MAX_*`, `MUTATION_INSTANCE_LIMIT`, `EXECUTION_TIMEOUT_SECONDS`.
  - Attack surface toggles: `ALLOW_INTROSPECTION_QUERIES`, `ALLOW_DID_YOU_MEAN_SUGGESTIONS`, `GRAPHIQL_ENABLED`,
    `FILE_UPLOAD_ENABLED`, `AUTOMATIC_PERSISTED_QUERIES`, `PERSISTED_DOCUMENTS_ONLY`, `ALLOW_MUTATIONS_WITH_*`.
  - Error output: `INCLUDE_ERROR_TRACEBACK`, `NO_ERROR_LOCATION`, `ERROR_MASKING_PREDICATE`.
  - Routing and deployment: `GRAPHQL_PATH`, `GRAPHQL_VIEW_NAME`, `WEBSOCKET_PATH`, `PERSISTED_DOCUMENTS_PATH`,
    `PERSISTED_DOCUMENTS_VIEW_NAME`, `ASYNC`, `SCHEMA`, `REQUEST_CACHE_ALIAS`, `VISIBILITY_CACHE_ALIAS`.
  - Integration hooks: `ADDITIONAL_LIFECYCLE_HOOKS`, `ADDITIONAL_VALIDATION_RULES`, `PERSISTED_DOCUMENTS_PERMISSION_CALLBACK`,
    `WEBSOCKET_CONNECTION_INIT_HOOK`, `WEBSOCKET_PING_HOOK`, `WEBSOCKET_PONG_HOOK`.
- **Mixed kinds.** Only part of each kind is strict. The rest is a `nit`.
  - Wire protocol: names and toggles are strict (`ALLOW_QUERIES_WITH_*`, `EXPERIMENTAL_INCREMENTAL_DELIVERY`,
    `EXPERIMENTAL_FRAGMENT_ARGUMENTS`, `SSE_TOKEN_*`, `USE_SSE_DISTINCT_CONNECTIONS_FOR_HTTP_1`,
    `INCREMENTAL_DELIVERY_EARLY_EXECUTION`). Intervals and timeouts are a `nit`
    (`SSE_KEEP_ALIVE_INTERVAL`, `SSE_OPERATION_STREAM_OPEN_TIMEOUT`, `MULTIPART_MIXED_HEARTBEAT_INTERVAL`,
    `INCREMENTAL_DELIVERY_HEARTBEAT_INTERVAL`, `WEBSOCKET_CONNECTION_INIT_TIMEOUT_SECONDS`).
  - Caching: turning a cache on or changing a predicate or extra context is strict
    (`ENTRYPOINT_DEFAULT_CACHE_TIME`, `REQUEST_CACHE_READ_PREDICATE`, `REQUEST_CACHE_WRITE_PREDICATE`,
    `REQUEST_CACHE_EXTRA_CONTEXT`, `VISIBILITY_CACHE_EXTRA_CONTEXT`). A prefix or timeout is a `nit`
    (`REQUEST_CACHE_PREFIX`, `VISIBILITY_CACHE_PREFIX`, `VISIBILITY_CACHE_TIMEOUT`).
  - Replaceable classes (`EXECUTOR_CLASS`, `OPTIMIZER_CLASS`, `SDL_PRINTER`, `SUBSCRIPTION_BROKER_CLASS`):
    strict when observable behavior changes.
  - Observability: the variables callbacks (`*_VARIABLES_CALLBACK`), `DATADOG_SERVICE_NAME` and
    `SENTRY_REPORT_ERROR_PREDICATE` are strict, because they can leak personal data or break alerts.
    Span callbacks (`*_SPAN_CALLBACK`) and skip predicates (`*_SKIP_FIELD_SPANS_PREDICATE`) are a `nit`.
  - `ERROR_MASKING_MESSAGE`: a `nit`.
- **Light kinds.** A changed default is a `nit`.
  - Performance: `PARSE_CACHE_MAX_SIZE`, `VALIDATION_CACHE_MAX_SIZE`, `DISABLE_ONLY_FIELDS_OPTIMIZATION`.
  - Developer tooling: `TESTING_CLIENT_*`, `GRAPHIQL_SSE_*`, `MUTATION_INPUT_DATA_TYPES_MODULE`.
  - Extension keys (`*_EXTENSIONS_KEY`). Users read them through `undine_settings`, so a removal is still `must fix`.
  - Internal name keys get no finding: `PAGINATION_*_KEY`, `PREFETCH_HACK_CACHE_KEY`, `PG_TEXT_SEARCH_PREFIX`,
    `VISIBILITY_MEMO_ATTRIBUTE`, `SSE_STREAM_SESSION_PREFIX`.

Renames and removals:

- A rename with an entry in `REMOVED_SETTINGS` that maps the old name to the new one gets no finding.
  The user gets an error at startup that names the new setting.
- A rename that changes what the setting holds is a removal plus a new setting.
- A removal is `must fix`, except for performance, developer tooling and internal name keys.
- A rename or removal without a `REMOVED_SETTINGS` entry is `must fix`.

## Keeping this doc current

A new public name, hook, setting or command gets its place in this doc in the same pull request.
