# Public API tiers

Undine does not use the "underscore means private" rule. Users can import almost any module.
So the public API reviewer of the factory (`review-skills.md`) cannot decide what is public by the name.
It needs a doc that ranks the API in tiers. A change in a high tier gets a strict review.
A change in a low tier gets a light one.

The result is `.agents/docs/public-api.md`. The user decides the tiers. This plan makes a draft
from data, and the user corrects it.

## What is known

Counted on 12.12.26 at `5992ae0`. Import lines in `docs/` by module (`from undine... import`):

```text
352 undine
 28 undine.federation
 26 undine.typing
 24 undine.exceptions
 15 undine.hooks
 11 undine.relay
  6 undine.converters
  5 undine.utils.model_utils
  5 undine.optimizer
  3 undine.scalars
  3 undine.integrations.channels
  2 undine.subscriptions
  2 undine.pagination
  1 undine.utils.graphql.websocket
  1 undine.utils.graphql.type_registry
  1 undine.scalars.datetime
  1 undine.integrations.sentry
  1 undine.directives
```

`undine/__init__.py` exports: `Calculation`, `CalculationArgument`, `DataLoader`, `Directive`,
`DirectiveArgument`, `Entrypoint`, `Field`, `Filter`, `FilterSet`, `GQLInfo`, `Input`,
`InterfaceField`, `InterfaceType`, `MutationType`, `Order`, `OrderSet`, `QueryType`, `RootType`,
`UnionType` and `create_schema`.

The API is more than Python imports. These also reach users:

- Setting names and their defaults in `undine/settings.py` (see `.agents/docs/library-settings.md`).
- The GraphQL schema that Undine generates. A changed type name, field name, nullability or
  argument breaks the clients of a user's API, even when no Python code changes.
- The HTTP behavior: URLs, status codes, content types, and the error format.
- The names of the class-level hooks that users override, such as `__permissions__`.
- Import strings in settings that point at Undine functions.

## The work

1. **Collect the data.**
   - Count imports in `docs/` per name, not only per module (`from undine.hooks import X` counts for `X`).
   - Count uses in public code on GitHub with `gh search code "from undine" --language python`.
     Read-only. Skip the undine repository itself and its forks.
     Group the hits per imported name.
2. **Draft the tiers** with this rule:
   - Tier 1: the package root exports, every setting, the generated GraphQL schema shape,
     the HTTP behavior, and the hooks that users override. A break here reaches almost every user.
   - Tier 2: names that the docs import or that public code on GitHub uses,
     and that are not in tier 1.
   - Tier 3: everything else.
3. **Show the draft to the user.** Move names between tiers as the user says.
4. **Write `.agents/docs/public-api.md`** with these sections:
   - "Tiers": the table of names per tier. Group by module when a whole module is in one tier.
   - "What counts as breaking": removed or renamed names, changed signatures, changed defaults,
     changed generated schema, changed HTTP behavior, changed error codes or messages that users match on.
   - "Review by tier": for tier 1 and 2, a breaking change is a `must fix` finding unless the issue asks
     for the break. The reviewer looks for a non-breaking option first: a new argument with the old default,
     a new name with the old one kept, or a setting. For tier 3, a breaking change is a `nit` that
     the pull request description must list.
   - "Keeping this doc current": a new public name gets a tier in the same pull request.
   The severity words come from `.agents/docs/review-findings.md` (`review-skills.md`).
   If that doc does not exist yet, use the words and leave the link for that plan to add.
5. **Link the doc** from "Detailed guides" in `AGENTS.md`.

## Done when

- The user has accepted the tier table.
- Every name exported by `undine/__init__.py` and every module under `undine/` has a tier.

## Corrections after implementation

Added during implementation. The original steps above are unchanged.

- **No GitHub data.** No public code on GitHub uses Undine. Every hit for "from undine" outside the
  undine repository is a different project with the same name. So the doc uses only the docs data.
- **Two levels, not three.** The plan gave tier 1 and tier 2 the same review rule, so tier 2 did nothing
  for the reviewer. The user chose two levels: public and internal.
- **Settings have kinds.** A changed default does not matter the same for every setting. The doc rates
  settings by the kind of their effect. A rename with a `REMOVED_SETTINGS` entry gets no finding,
  because the user sees a startup error that names the new setting.
- **Schema shape is its own doc.** What decides the generated schema is large enough for a separate review.
  It is in `.agents/docs/schema-shape.md`, and `public-api.md` links to it.
- **More public surfaces.** The plan missed `mypy_undine`, `pytest_undine`, the management commands,
  the persisted documents model, and the transport standards. Undine follows GraphQL over HTTP,
  WebSocket and SSE, so a change is judged against the standard, not against the old behavior.
- **No `RENAMED_SETTINGS`.** `library-settings.md` named a dict that does not exist. Renames go to `REMOVED_SETTINGS`.
