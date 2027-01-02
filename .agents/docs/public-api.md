# Public API

Users can import almost any module of Undine, so the lack of a leading underscore does not make a name public.
The contract decides, and this doc gives its rules. A leading underscore does make a name internal.
There are three levels: **public**, **semi-public** and **internal**. A change to public API gets a strict review.
The levels are the meaning of "public" and "internal" in every Undine doc, including [Code style](code-style.md).

## Public

The contract, [`contract.toml`](../skills/undine-api-review/contract.toml), defines the public API.
`just api-check` checks the code against the contract and its snapshots, and CI runs the same check.

### Public scope

The public scope is where public, semi-public and internal names mix:

- The root exports of `undine`.
- The names in the `__all__` of every module in `[modules]`, the modules that have a public name.
- The members of every public or semi-public class, including the members of its metaclass and its Undine base classes.

The contract lists every name and member in the public scope as public, semi-public or internal,
and the check fails on an unlisted one. Members with a single leading underscore are not in the public scope.
The contract does not list them. A name with a single leading underscore in `__all__` is an error.
Everything outside the public scope is internal, and the contract does not list it.

### What is public

Use these rules when you put a new name in the contract:

- Names that the docs import or show, and the members that the docs use.
- Hooks that users override. Dunder methods that users override, such as `__permissions__`, are public.
  Dunder methods that wire classes together, such as `__connect__`, are internal.
- Decorators on members, such as `.permissions` and `.resolve`.
- Constructor arguments, including class keyword arguments and directive arguments.
- The base classes and protocols that replacements of a setting implement.
- The `pytest_undine` fixtures and the client API they return. The `mypy_undine` plugin is public only by the name
  that users enable. Its internals can change freely.

Put a public or semi-public callable under `[overridden]` when Undine calls it and users supply their own version:
a hook, an override point of a replaceable class, or a function that users replace through settings.
The signature rules depend on it (see "Signature changes").

### Contract of import-string defaults

For a callable that a setting points at by default, the import path is part of the contract,
because a user setting can point at it. The rest of the contract depends on the target:

- Classes that users subclass: the methods that Undine calls and that subclasses override.
- Functions that users replace: the signature and the meaning of the return value.
- No-op functions: the signature. For `default_permission_callback`, "raise `GraphQLError` to deny" is part of it.
- `example_schema`: an example only, no contract.

### Generated schema

The shape of the schema that Undine generates. [Schema shape](schema-shape.md) lists what decides it,
the code that looks internal but changes it, and how to check a change.

### Wire behavior

- HTTP: the routes in `undine/http/urls.py` and `undine/persisted_documents/urls.py`,
  status codes, content types, and the error format.
- Undine implements GraphQL over HTTP, GraphQL over WebSocket and GraphQL over SSE.
  Judge a change against the standard, not against the old behavior.
  A change toward the standard is correct, even when it breaks. A change away from it is `must fix`.

### Other public surfaces

- Management commands: their names and flags.
- The persisted documents model and its migrations.

## Semi-public

Semi-public API is supported, but few users need it. An example is `UndineExecutor`,
which users replace through a setting, and whose methods follow the executor of graphql-core.
The promise is weaker than for public API:

- Users can import, call and subclass it. The mypy plugin's `check_internals` option does not report it.
- A breaking change can come in a minor release. The release notes must list it. It needs no deprecation period.

The rules in "What is public" and "Signature changes" decide whether a change breaks, like for public API.
A member does not have a higher level than its class.
So a member of a semi-public class is semi-public or internal.

Make a name semi-public when users need it for a rare task, such as replacing a part of Undine,
and its interface follows a part that changes often.

Callables that settings point at by default, and the documented alternatives such as `never_mask_error`,
are public or semi-public. Make one public when the docs show it for a normal task.
Make it semi-public when users pick it only to opt in or out of a behavior.

## Internal

Everything that is not public or semi-public. A name with a single leading underscore is always internal.
Give a name a leading underscore when it can never become public or semi-public. A dunder name gets its level
from the contract, like any other name.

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
- **Semi-public**: a breaking change gets no finding when the pull request description lists it,
  so that the release notes name it. A break that the description does not list is a `must fix` finding.
- **Internal**: a removed or renamed name, or a changed signature, is a `nit`.
  The pull request description must list it, because users can import it.

## Review settings

Every setting is public. Each one has a kind in `[settings]` of the contract,
and `[kinds]` gives the rule for a changed default of each kind.

Renames and removals:

- A rename with an entry in `REMOVED_SETTINGS` that maps the old name to the new one gets no finding.
  The user gets an error at startup that names the new setting.
- A rename that changes what the setting holds is a removal plus a new setting.
- A removal is `must fix`, except for the kinds `performance`, `tooling` and `internal-key`.
- A rename or removal without a `REMOVED_SETTINGS` entry is `must fix`.

## Keeping the contract current

A new name or member in the public scope, and a new setting, gets its entry in the contract in the same pull request.
Run `just api` after the change, and commit the snapshots with it.
`just api` also writes [`mypy_undine/public_api.py`](../../mypy_undine/public_api.py),
the public names that the mypy plugin's `check_internals` option uses.
