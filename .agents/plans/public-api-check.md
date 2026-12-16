# Public API check

Undine does not use the "underscore means private" rule. So the public API needs an explicit definition,
and a check that catches breaking changes to it.

The design has three parts:

- A **contract**: a hand-written file that is the rule that replaces the underscore convention.
  It is complete, not short. It classifies every name in the **public scope** as public or internal,
  and gives every setting a kind.
- **Snapshots**: generated files that record the current shape of everything the contract lists.
  A command writes them, and CI fails when the code no longer matches them.
  A breaking change shows as a diff in a snapshot file, inside the pull request.
  The command also classifies each signature change as safe, breaking or review,
  with the rules in "Signature changes" in `.agents/docs/public-api.md`.
- A **skill** that reads the snapshot diff, rates each change with `.agents/docs/public-api.md`,
  and checks that each break is justified and that the contract is complete.

The generated schema shape has no snapshot. No single schema can use every combination of settings,
class arguments, model field options and converters, so a snapshot schema would cover only a sample.
The tests already assert the SDL of single types, one feature combination each, and they grow with the features.
The skill reviews changes to those assertions instead.

## What is known

- `.agents/docs/public-api.md` defines what is public and the review rules. `.agents/docs/schema-shape.md`
  defines what decides the schema shape.
- Dev tools are management commands in `example_project/app/management/commands/`, for example
  `generate_test_mypy_yml`. They get Django setup for free, and coverage omits `example_project/*`.
- Class keyword arguments are TypedDicts in `undine/typing.py`, used as `**kwargs: Unpack[QueryTypeParams]`
  in the metaclass `__new__` (for example `undine/query.py:75-80`).
- Undine modules use `from __future__ import annotations`, so annotations are strings. Their text is stable
  across Python versions.
- The test workflow runs nox across Python and Django versions through a shared workflow.
  The check runs in its own job with the locked environment, so the snapshots do not vary between versions.
- Many tests assert the SDL of single types with `str(SomeType) == cleandoc(...)`, for example in
  `tests/test_utils/test_graphql/test_sdl_printer.py`, `tests/test_query/` and `tests/test_mutation/`.
- Repository skills are in `.agents/skills/`. `undine-review` is the review skill.
- `mypy_undine` and `pytest_undine` are enabled through entry points in `pyproject.toml`
  (`mypy.plugins` and `pytest11`).

## Files

The contract and the snapshots are in `.agents/skills/undine-api-review/`, next to the skill that reads them:

- `SKILL.md`: the skill.
- `contract.toml`: hand-written.
- `python.txt`: generated. Public names, signatures, class members, class keyword arguments, enum values.
- `settings.txt`: generated. Every setting with its default and its kind.
- `commands.txt`: generated. Management command names and their flags.
- `entry-points.txt`: generated. The `mypy.plugins` and `pytest11` entry points.

Snapshots are text with one item per line, sorted, so that a diff shows one change per line.

## Public scope

The public scope is where public and internal names mix, so it is where a decision is needed:

- The root exports of `undine`.
- The names in the `__all__` of every module that has a public name.
- The members of every public class, including the members of its metaclass and of its Undine base classes.

Everything outside the public scope is internal, and the contract does not list it.
About 1,200 module-level names and 5,700 class members exist in `undine/`. The public scope is a small part of that.

## Contract format

```toml
[modules]
# Modules that have a public name. Their __all__ is in the public scope.
public = ["undine", "undine.relay", "undine.pagination", ...]

[names]
public = ["undine.QueryType", "undine.relay.Connection", ...]
internal = ["undine.hooks.ExecutionLifecycleHookManager", ...]

[members]
# Every member of every public class.
public = ["undine.QueryType.__permissions__", "undine.Field.resolve", ...]
internal = ["undine.QueryType.__connect__", ...]

[overridden]
# Public names and members that Undine calls and users supply their own version of.
# Every entry is also in names.public or members.public. Everything else that is public is called.
public = ["undine.QueryType.__permissions__", "undine.utils.graphql.utils.should_mask_error", ...]

[settings]
# Every setting is public, so every setting has a kind.
CAMEL_CASE_SCHEMA_FIELDS = "schema-shape"
PARSE_CACHE_MAX_SIZE = "performance"
```

The setting kinds are the kinds in "Review settings" in `.agents/docs/public-api.md`.
Each kind is one short slug.

## Snapshot content

- Each public name: its kind (class, function, constant, module) and, for callables, its signature.
- Each public member: its signature, or its kind for attributes and properties.
- Classes with a metaclass: the class keyword arguments, expanded from the `Unpack[...]` TypedDict
  into one line per key with its type.
- `TypedDict` and `Enum` classes: their keys or members and values. This covers `UndineErrorCodes`.
- Signatures: written as Python parameter syntax, for example
  `undine.Field.resolve(self, func: GraphQLFieldResolver | None = None, /) -> GraphQLFieldResolver`,
  so that the check can parse an old line back with `ast`. Annotations are the source text.
  Memory addresses in a `repr` (`at 0x...`) are replaced with a fixed text, so that sentinel defaults are stable.
- Settings: `NAME = repr(default)  [kind]`.
- Commands: the command name, then one line per flag with its `dest`, `nargs`, `const` and `default`, from `create_parser`.

## Signature classification

`--check` compares each changed signature in the old snapshot with the current code, parameter by parameter.
It uses the "Called" or "Overridden" column of the table in `.agents/docs/public-api.md`,
by whether the contract lists the callable under `[overridden]`. Each change gets one of three results:

- **breaking**: a row that says breaking.
- **safe**: a row that says safe.
- **review**: a changed annotation. Wider or narrower needs type knowledge, so the skill decides.

When one signature has several changes, the worst result wins. Class keyword arguments use the `TypedDict` rows.
A removed name or member is breaking. A new name or member is safe.

`--check` prints the result next to each diff line. The result does not change the exit code:
any difference fails the check, so that the snapshots stay current.

## The work

1. **Draft the contract.**
   - Write a throwaway script that lists the candidates: the root exports, the `__all__` of every module that
     `.agents/docs/public-api.md` names, every member of every candidate class, and every setting.
   - Classify them with the rules in `.agents/docs/public-api.md`. Use the settings kinds from its "Review settings" section.
   - Include the classes and functions that settings point at by default, and the base classes and protocols
     that replacements implement (`SubscriptionBroker`, `DocstringParserProtocol`), as public names.
   - Put the user hooks, the override points of the replaceable classes, and the functions that users replace
     through settings under `[overridden]`.
   - Show the user the member classification per class, because it is the largest part. Move members as the user says.
   - Write `.agents/skills/undine-api-review/contract.toml`.
2. **Write the `public_api` command** in `example_project/app/management/commands/public_api.py`.
   - `python manage.py public_api` writes every snapshot.
   - `python manage.py public_api --check` compares the code with the snapshots and exits non-zero on any difference.
     It prints a unified diff per file, with the result from "Signature classification" on each signature change.
3. **Add contract errors** to `--check`. Each one fails the check and names the item:
   - A name or member in the public scope that the contract lists as neither public nor internal.
   - A name in both lists.
   - An `[overridden]` entry that is not also public.
   - A setting with no kind, or with a kind that is not one of the known slugs.
   - A contract entry that does not resolve to an object, unless the snapshot diff already shows its removal.
4. **Write the snapshots** with the command and commit them.
5. **Add `just` recipes**: `api` writes the snapshots, `api-check` runs the check.
6. **Add a CI job** "Check public API" to `.github/workflows/test.yml`. It installs the locked environment
   with `uv sync --locked` and runs `just api-check`. Add `.agents/skills/undine-api-review/**` to the `push` paths of the workflow.
7. **Make the contract the single source of truth.** In `.agents/docs/public-api.md`, replace the name lists
   and the per-setting lists with a pointer to `.agents/skills/undine-api-review/contract.toml`. Keep the rules, the kind definitions,
   the wire behavior rule and the contract for import-string defaults in the doc.
8. **Write the skill** `.agents/skills/undine-api-review/SKILL.md`. Read `writing-for-agents` first. Its steps:
   1. Run `just api-check`. A contract error is a `must fix` finding.
   2. Take the snapshot diff against the merge base.
   3. Rate each changed line with `.agents/docs/public-api.md`. A breaking signature change is `must fix`,
      and a safe one gets no finding. Decide each review result with the type rows of "Signature changes".
      Rate other lines by "What counts as breaking" and the setting kind.
   4. For each `must fix` break, find the justification in the linked issue or the pull request description
      (`gh pr view`). With no pull request, ask the user. A break without a justification stays `must fix`.
   5. Check each name that the change adds to the contract. A new public name needs a reason to be public,
      and a new internal name in the public scope needs a reason to be internal.
      Check new modules too (`git diff` against the merge base). A new module meant for users is a `must fix` finding
      until the contract lists it under `[modules]`.
   6. Review the schema shape. A changed or removed SDL assertion in `tests/` is a shape change of public API.
      For a change in the paths that `.agents/docs/schema-shape.md` lists under "What decides the shape" and "Traps",
      check that a test asserts the affected SDL. A shape change that no test shows is a `must fix` finding.
   7. Review wire behavior against the GraphQL over HTTP, WebSocket and SSE standards. The check does not cover it.
9. **Point `undine-review` to the new skill.** Add a step that runs `undine-api-review` when the change touches
   `undine/`, `mypy_undine/`, `pytest_undine/`, `pyproject.toml` or `.agents/skills/undine-api-review/`.

## Done when

- The user has accepted the contract.
- `just api-check` passes on the final commit.
- Each of these test edits makes `just api-check` fail with a clear message, and is reverted after:
  a removed public name, a removed parameter, a changed default, a changed setting default,
  a new setting without a kind, a removed member of a public class, a changed class keyword argument,
  a new unlisted member on a public class, and a new unlisted name in the `__all__` of a public module.
- The check prints the right result for each of these test edits:
  a new keyword-only parameter with a default on a called method (safe),
  the same on an overridden hook (breaking), a parameter moved to keyword-only on a called method (breaking),
  a required parameter made optional (safe), and a changed annotation (review).
- The CI job runs on a pull request.

## Corrections after implementation

Added during implementation. The original steps above are unchanged.

- **One line per parameter.** Signatures are not written as Python syntax for `ast`. Each callable has a header line
  (`name -> return`) and one line per parameter (`name [index] kind parameter: annotation = default`).
  The diff then shows the exact parameter that changed, and a `repr` such as `<object object at 0x...>`
  does not need to parse as Python.
- **`Unpack` in every signature.** `Field.__init__` and other constructors take `**kwargs: Unpack[FieldParams]`,
  so the real parameters are `TypedDict` keys. The snapshot expands them into keyword-only parameters
  in every signature, not only for class keyword arguments. `typing.get_type_hints` fails on these signatures,
  because the `TypedDict`s are imported only under `TYPE_CHECKING`, so the command looks them up in `undine.typing`.
- **`--base REF`.** When the author has already run `just api`, `--check` shows no difference.
  `--check --base <merge-base>` reads the old snapshots from git, so the skill gets the classification of the whole change.
- **`[kinds]` in the contract.** The command needs the list of setting kinds, so the contract holds each kind slug
  with its review rule. `.agents/docs/public-api.md` points to it instead of listing settings per kind.
- **Generated members are skipped.** Functions that a library adds to Undine classes, such as the `__init__`
  of `typing.Protocol` and the `__replace__` of dataclasses, are not members.
- **Python versions.** Before Python 3.14, `TypedDict` annotations are `ForwardRef` objects. The command unwraps them,
  so the snapshots are the same on Python 3.12 to 3.15.
