# Public API check

Undine does not use the "underscore means private" rule. So the public API needs an explicit definition,
and a check that catches breaking changes to it.

The design has three parts:

- A **contract**: a hand-written file that lists every public name, every public member of public classes,
  and the kind of every setting. It is the rule that replaces the underscore convention, so it is complete, not short.
  Everything that the contract does not list is internal.
- **Snapshots**: generated files that record the current shape of everything the contract lists.
  A command writes them, and CI fails when the code no longer matches them.
  A breaking change shows as a diff in a snapshot file, inside the pull request.
- A **skill** that reads the snapshot diff, rates each change with `.agents/docs/public-api.md`,
  and checks that each break is justified and that the contract is complete.

## What is known

- `.agents/docs/public-api.md` defines what is public and the review rules. `.agents/docs/schema-shape.md`
  defines what decides the schema shape.
- Dev tools are management commands in `example_project/app/management/commands/`, for example
  `generate_test_mypy_yml`. They get Django setup for free, and coverage omits `example_project/*`.
- `print_schema --check PATH` in `undine/management/commands/print_schema.py` already compares the schema
  with a committed SDL file.
- Class keyword arguments are TypedDicts in `undine/typing.py`, used as `**kwargs: Unpack[QueryTypeParams]`
  in the metaclass `__new__` (for example `undine/query.py:75-80`).
- Undine modules use `from __future__ import annotations`, so annotations are strings. Their text is stable
  across Python versions.
- The test workflow runs nox across Python and Django versions through a shared workflow.
  The schema depends on the Django version (lookups), so the check runs only in the locked environment.
- Repository skills are in `.agents/skills/`. `undine-review` is the review skill.
- `mypy_undine` and `pytest_undine` are enabled through entry points in `pyproject.toml`
  (`mypy.plugins` and `pytest11`).

## Files

The contract and the snapshots are in `.agents/skills/undine-api-review/`, next to the skill that reads them:

- `SKILL.md`: the skill.
- `contract.toml`: hand-written.
- `python.txt`: generated. Public names, signatures, class members, class keyword arguments, enum values.
- `settings.txt`: generated. Every setting with its default and its kind.
- `schema.graphql`: generated. The SDL of the snapshot schema (see "Snapshot schema").
- `commands.txt`: generated. Management command names and their flags.
- `entry-points.txt`: generated. The `mypy.plugins` and `pytest11` entry points.

Snapshots are text with one item per line, sorted, so that a diff shows one change per line.

## Contract format

```toml
[names]
public = ["undine.QueryType", "undine.relay.Connection", ...]

[members]
# The public members of public classes. Other members are internal.
public = ["undine.QueryType.__permissions__", "undine.Field.resolve", ...]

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
- Signatures: parameter names, kinds, annotation text and default `repr`.
  Memory addresses in a `repr` (`at 0x...`) are replaced with a fixed text, so that sentinel defaults are stable.
- Settings: `NAME = repr(default)  [kind]`.
- Commands: the command name, then one line per flag with its `dest`, `nargs`, `const` and `default`, from `create_parser`.

## Snapshot schema

The schema snapshot does not depend on the example project schema. It uses its own schema, made only for the snapshot:

- A Django app `example_project/public_api/` with its own models and its own schema module.
  It lives in the example project only to get Django setup. Nothing else in the example project imports it.
- The models cover the inputs in "Django model data" in `.agents/docs/schema-shape.md`: each common field type,
  `null`, `blank`, `default`, `choices` on `CharField` and `IntegerField`, `help_text`, every relation kind,
  a `GenericForeignKey`, and a non-integer primary key.
- The schema uses every class from the root exports, Relay, offset pagination, an error union, a `TypedDict`
  return type, a custom directive, and each built-in scalar.
- The command builds it with the settings in "Settings" in `.agents/docs/schema-shape.md` turned on,
  through `override_settings`. So the snapshot does not depend on the example project settings either.
  Undine reads most of these settings when the classes are created, so the override is active
  before the command imports the snapshot schema module.

## The work

1. **Draft the contract.**
   - Write a throwaway script that lists the candidates: the root exports, the `__all__` of every module that
     `.agents/docs/public-api.md` names, every member of every candidate class, and every setting.
   - Classify them with the rules in `.agents/docs/public-api.md`. Use the settings kinds from its "Review settings" section.
   - Show the user the member classification per class, because it is the largest part. Move members as the user says.
   - Write `.agents/skills/undine-api-review/contract.toml`.
2. **Write the snapshot schema app** described in "Snapshot schema". Add it to `INSTALLED_APPS` of the example project.
3. **Write the `public_api` command** in `example_project/public_api/management/commands/public_api.py`.
   - `python manage.py public_api` writes every snapshot.
   - `python manage.py public_api --check` compares the code with the snapshots and exits non-zero on any difference.
     It prints a unified diff per file.
   - The schema snapshot prints the snapshot schema with the same printer as `print_schema`.
4. **Add contract errors** to `--check`. Each one fails the check and names the item:
   - A setting with no kind, or with a kind that is not one of the known slugs.
   - A contract entry that does not resolve to an object, unless the snapshot diff already shows its removal.
5. **Write the snapshots** with the command and commit them.
6. **Add `just` recipes**: `api` writes the snapshots, `api-check` runs the check.
7. **Add a CI job** "Check public API" to `.github/workflows/test.yml`. It installs the locked environment
   with `uv sync --locked` and runs `just api-check`. Add `.agents/skills/undine-api-review/**` to the `push` paths of the workflow.
8. **Make the contract the single source of truth.** In `.agents/docs/public-api.md`, replace the name lists
   and the per-setting lists with a pointer to `.agents/skills/undine-api-review/contract.toml`. Keep the rules, the kind definitions,
   the wire behavior rule and the contract for import-string defaults in the doc.
9. **Write the skill** `.agents/skills/undine-api-review/SKILL.md`. Read `writing-for-agents` first. Its steps:
   1. Run `just api-check`. A contract error is a `must fix` finding.
   2. Take the snapshot diff against the merge base.
   3. Rate each changed line with `.agents/docs/public-api.md`: the level of the name, "What counts as breaking",
      and the setting kind.
   4. For each `must fix` break, find the justification in the linked issue or the pull request description
      (`gh pr view`). With no pull request, ask the user. A break without a justification stays `must fix`.
   5. Find the names and class members that the change adds (`git diff` against the merge base).
      For each one, decide whether it is public. A new public name that the contract does not list is a `must fix` finding.
   6. Review wire behavior against the GraphQL over HTTP, WebSocket and SSE standards. The check does not cover it.
10. **Point `undine-review` to the new skill.** Add a step that runs `undine-api-review` when the change touches
       `undine/`, `mypy_undine/`, `pytest_undine/`, `pyproject.toml` or `.agents/skills/undine-api-review/`.

## Done when

- The user has accepted the contract.
- `just api-check` passes on the final commit.
- Each of these test edits makes `just api-check` fail with a clear message, and is reverted after:
  a removed public name, a removed parameter, a changed default, a changed setting default,
  a new setting without a kind, a removed member of a public class, a changed class keyword argument,
  and a changed field in the snapshot schema.
- The CI job runs on a pull request.
