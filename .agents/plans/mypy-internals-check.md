# Mypy check for Undine internals

Users can opt in to a mypy check that reports every use of Undine internals in their code.
The contract in `.agents/skills/undine-api-review/contract.toml` decides what is public.
Everything else in `undine` is internal.

## Decisions

- The check is in the `mypy_undine` plugin. It is off by default.
- Users turn it on in their mypy config, in the same style as other mypy plugins:
  - `mypy.ini` or `setup.cfg`: `check_internals = true` in a `[mypy.plugins.mypy_undine]` section.
  - `pyproject.toml`: `check_internals = true` in a `[tool.mypy_undine]` table.
- Each report has the error code `undine-internal`, so users can turn it off per line
  (`# type: ignore[undine-internal]`) or per project (`disable_error_code`).
- The check reports uses of objects. It does not report import paths. A public object that is imported
  from an internal module path is not reported.

## What is known

- The plugin API has no hook for imports. These hooks see uses: `get_function_hook`, `get_method_hook`,
  `get_attribute_hook`, `get_class_attribute_hook`, `get_base_class_hook` and `get_type_analyze_hook`.
  A spike with mypy 2.4 showed which full name each hook gets:
  - `get_function_hook`, `get_attribute_hook`, `get_base_class_hook` and `get_type_analyze_hook` get the full name
    where the object is defined. `from undine import QueryType` and `from undine.query import QueryType` both give
    `undine.query.QueryType`. A module attribute call such as `undine.utils.text.to_camel_case(...)` reaches
    `get_function_hook` too. An instance attribute such as `loader.loop` gives `undine.dataloaders.DataLoader.loop`.
  - `get_method_hook` and `get_class_attribute_hook` get the name of the receiver's class. A call `loader.load(1)`
    on a user subclass `MyLoader` gives `<user module>.MyLoader.load`. The defining class is found by walking
    the MRO of the receiver's `TypeInfo` to the first class that defines the name.
  - The hooks also fire for uses inside Undine itself and inside other libraries. The use is in user code when its
    module does not start with `undine`. Checker hooks give the file as `ctx.api.path`.
    The semantic analyzer hooks (`get_base_class_hook`) give the module as `ctx.api.cur_mod_id`.
- An import that is never used is not reported. A value use that no hook sees,
  such as `isinstance(x, SomeInternalClass)`, is not reported either. An override of an internal method in a user
  subclass is not reported, because a method definition is not a use.
- The contract does not list instance attributes. The `public_api` command reads members from the class `__dict__`
  and the annotations, so an attribute that only a `self.x = ...` assignment creates is not a member.
  Mypy sees these attributes, so the check needs them classified. A removed instance attribute also does not show
  in the snapshot today.
- `mypy_undine/main.py` already uses `get_base_class_hook` and `get_class_decorator_hook_2`.
  The new check runs in addition to the existing behavior of those hooks.
- Plugin hooks must not depend on global state that the incremental cache does not see
  (`.agents/docs/mypy-plugin-development.md`). `Plugin.report_config_data` must include the option,
  so that mypy invalidates its cache when a user turns the check on or off.
- `mypy_undine` reads no config today. The option is read from `options.config_file`.
- The contract is not in the wheel, because `.agents/` is not packaged. The plugin needs the public names at runtime.
- The contract lists import paths. A public class re-exported from `undine` has its definition in another module,
  for example `undine.QueryType` is defined as `undine.query.QueryType`.
- The docs import these internal names. The decisions for each:
  - `undine.directives.Directive` and `DirectiveArgument`: the snippet
    `docs/snippets/federation/from_context_directive.py` imports them from `undine` instead.
  - `undine.integrations.sentry.RecordedSpan`: public.
  - `undine.utils.graphql.websocket.WebSocketRequest`: public.
  - `undine.utils.model_utils.SubqueryCount`: public.
  - `undine.utils.graphql.type_registry`: the module and its non-underscore functions are public.
    `GRAPHQL_REGISTRY` is a variable, and it stays internal.
  - `undine.utils.model_utils.get_model_field`: internal. It is used only on the "Hacking Undine" page.
- The types in the signatures that settings expect are public when they come from Undine.
  Of those, these are not public yet: `RecordedSpan`, `WebSocketRequest`,
  `undine.typing.PersistedDocumentsPermissionsCallback`, `undine.typing.WebSocketConnectionInitHook`,
  `undine.typing.WebSocketConnectionPingHook` and `undine.typing.WebSocketConnectionPongHook`.

## The work

1. **Update the contract.**
   - Make public the names in the last two bullets of "What is known".
   - Make every non-underscore member of `RecordedSpan` and `WebSocketRequest` public.
     They describe objects that Undine passes to user callbacks.
   - Add `undine.integrations.sentry`, `undine.utils.graphql.websocket`, `undine.utils.model_utils`
     and `undine.utils.graphql.type_registry` to `[modules]`. Their `__all__` is then in the public scope.
     Classify every name that the check reports as unlisted. Names not decided above are internal.
   - Change the import in `docs/snippets/federation/from_context_directive.py` to `from undine import ...`.
   - Run `just api` and check the snapshot diff: it shows only additions.
2. **Add instance attributes to the contract.**
   - In the `public_api` command, collect the instance attributes of each class in the member scope:
     the targets `self.<name>` of assignments (`=`, annotated, augmented) in every method of every Undine class
     in its MRO, found by parsing the class source with `ast`. Mypy treats an attribute assigned in any method
     as an instance attribute, so the command reads all methods, not only `__init__`.
   - They are members like the others: in the public scope, in the snapshot as
     `name: annotation [instance attribute]`, with `?` when the assignment has no annotation.
   - Classify each new member that the check reports as unlisted, with the rules in "What is public"
     in `.agents/docs/public-api.md`. Show the user the ones classified as public, and move them as the user says.
   - Run `just api`.
3. **Ship the public names.** The `public_api` command writes `mypy_undine/public_api.py` with two frozensets,
   keyed by the full name where each object is defined: public objects and public members.
   - A public object is every object that a public import path in the contract resolves to.
   - A public member is every public member in the contract, under the full name of its defining class.
   - `--check` compares the file with the contract, like the snapshots.
4. **Write the check** in a new module under `mypy_undine/`.
   - Read `check_internals` from the config file. Return it from `report_config_data`.
   - For each hook in "What is known", report a use in user code of a full name that starts with `undine.`
     and is not public. For method and class attribute hooks, resolve the defining class first.
     Message: `"<full name>" is internal to Undine and can change without notice.` Error code: `undine-internal`.
   - Return no callback when the option is off, so the check costs nothing by default.
   - In `get_base_class_hook`, run the check and keep the existing hook.
5. **Write mypy test cases** under `tests/test_mypy/` (see `.agents/docs/mypy-tests.md`):
   - The option is off: an internal call reports nothing.
   - The option is on: a call to an internal function, an internal attribute on a public class,
     an internal instance attribute,
     an inherited internal member on a user subclass, a subclass of an internal class,
     and an internal class in an annotation are each reported.
   - The option is on: the same uses of public objects report nothing, including a public object
     imported from its defining module.
   - The error code `undine-internal` can be ignored per line.
6. **Document the option** in the mypy section of `docs/integrations.md`: how to turn it on, what it reports,
   what it cannot see, and how to ignore one line.

## Done when

- `just api-check` passes.
- The mypy test cases pass.
- A mypy run with `check_internals = true` over `docs/snippets/` reports only
  `docs/snippets/hacking_undine/`.

## Corrections after implementation

Added during implementation. The original steps above are unchanged.

- **Two of the four modules were already public.** `undine.integrations.sentry` and `undine.utils.graphql.websocket`
  were in `[modules]`. Only `undine.utils.model_utils` and `undine.utils.graphql.type_registry` were added.
  `PersistedDocumentsPermissionsCallback` is not in `undine.typing.__all__`, so it is in `[names]` directly.
- **The docs run found more names that the docs use.** `LifecycleHookContext.request`, `.result`, `.source`
  and `.variables` were internal. `GQLContext` (the type of `info.context`) and `FunctionDispatcher.register`
  (`ScalarType.parse.register`) were not in the contract. All are public now, by the "members that the docs use" rule.
- **Members are reported only when the code names them.** Python calls many dunder methods without a name in the code:
  `@` calls `Directive.__rmatmul__`, a class statement calls `__init_subclass__`, a descriptor access calls `__get__`.
  The check reports a member only when the hook's expression is `obj.member`, `obj.member(...)` or `super().member`.
  Mypy creates the `__init_subclass__` call itself, and its callee has no line, so expressions without a line
  are skipped. Calls to internal objects that are not functions or classes (`__call__`) are not reported either.
- **The type analyze hook analyzes the type again.** A `get_type_analyze_hook` callback must return the analyzed type.
  The callback marks the full name, calls `ctx.api.analyze_type(ctx.type)`, and the hook getter returns no hook
  for a marked name.
- **User code is found by module name, not path.** Checker hooks use `TypeChecker.tree.fullname`.
  The type analyze hook reads `cur_mod_id` from the semantic analyzer behind the type analyzer.
  `undine`, `pytest_undine` and `mypy_undine` count as Undine code.
- **`report_config_data` includes a hash of the public names.** Without it, an Undine upgrade that changes only
  `mypy_undine/public_api.py` does not make mypy check the user modules again.
- **Values without a definition name.** Scalar instances and other values do not know their module,
  so `mypy_undine/public_api.py` lists every Undine module that holds the same object.
- **`--check` compares `mypy_undine/public_api.py` with the working tree**, also with `--base`,
  because the file is generated from the contract.
- **An invalid option value exits like a mypy option error.** An exception from a plugin constructor shows
  as a mypy internal error without its message. The plugin prints the error with mypy's `CapturableArgumentParser`
  and exits with code 2, like django-stubs.
