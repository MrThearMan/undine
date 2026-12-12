# Architecture doc

Undine has domain docs (`.agents/domain/`), one ADR and a coupling section in
`.agents/docs/code-style.md`. It has no doc that says which part of the library may depend on which.
The architecture reviewer of the factory (`review-skills.md`) checks changes against this doc,
so the doc must give rules that a reviewer can apply to a diff.

The result is two files:

- `.agents/docs/architecture.md`, written for agents.
- `tests/test_architecture.py`, a test that fails when a runtime import breaks the dependency direction.

The test catches import violations for free. The reviewer then spends its effort on what a test
cannot see: logic in the wrong layer, a helper in the wrong module, and coupling that the
code style doc warns about.

## What is known

Runtime imports between the top-level modules of `undine/` on 12.12.26 at `5992ae0`.
Imports under `if TYPE_CHECKING:` are left out. `undine` means the package root `undine/__init__.py`.
Made with a throwaway `ast` script that is not part of the repo.

```text
apps: integrations utils
brokers: exceptions settings utils
calculation: converters dataclasses directives exceptions parsers settings utils
converters: dataclasses exceptions federation mutation optimizer pagination parsers relay resolvers scalars settings subscriptions typing undine utils
dataclasses: query typing utils
dataloaders: exceptions
directives: converters dataclasses exceptions parsers settings undine utils
entrypoint: converters dataclasses directives parsers settings utils
exceptions: typing utils
execution: exceptions hooks http settings typing utils
federation: converters dataclasses directives entrypoint exceptions hooks interface parsers query schema settings undine utils
filtering: converters dataclasses directives exceptions parsers settings typing undine utils
hooks: exceptions parsers persisted_documents settings typing utils
http: exceptions execution integrations parsers settings utils
integrations: brokers exceptions hooks http parsers settings typing utils
interface: converters dataclasses directives exceptions parsers query settings utils
management: converters dataclasses exceptions parsers settings typing undine utils
mutation: converters dataclasses directives exceptions parsers query settings typing utils
optimizer: converters dataclasses exceptions relay settings undine utils
ordering: converters dataclasses directives exceptions parsers settings undine utils
pagination: exceptions optimizer settings undine utils
parsers: converters dataclasses exceptions http persisted_documents settings typing utils
persisted_documents: exceptions execution http settings utils
query: converters dataclasses directives exceptions parsers settings utils
relay: dataclasses exceptions optimizer pagination settings undine utils
resolvers: dataclasses exceptions optimizer relay settings typing undine utils
scalars: directives exceptions settings typing undine utils
schema: entrypoint exceptions settings utils
subscriptions: brokers exceptions utils
union: directives exceptions parsers settings utils
```

Imports from `undine/utils/` to modules outside `utils/`:

- `utils/graphql` imports `execution`, `federation` and `parsers`.
- `utils/model_utils` imports `integrations`.
- `utils/mutation_tree` imports `parsers`.
- `utils/visibility` imports `directives`, `entrypoint`, `federation` and the package root.

`converters` imports almost every module. This is by design: the converters are the dispatch
point for every type, see `.agents/adr/0001-converters-over-class-hierarchies.md`.

## The work

1. **Draft the layers.** Group the modules into layers from the data above and from the domain docs.
   A starting proposal, to be checked against the imports:
   - Foundation: `typing`, `dataclasses`, `exceptions`, `settings`, `utils/`.
   - Conversion: `converters/`, `parsers/`, `scalars/`.
   - Building blocks: `query`, `mutation`, `filtering`, `ordering`, `interface`, `union`,
     `calculation`, `directives`, `relay/`, `pagination`, `optimizer/`, `resolvers/`, `dataloaders`, `hooks`.
   - Schema assembly: `entrypoint`, `schema`.
   - Runtime: `execution`, `http/`, `subscriptions`, `brokers`, `persisted_documents/`.
   - Edges: `integrations/`, `federation/`, `management/`, `apps`.

   Imports that only go into `converters` from a building block are expected (the ADR).
   Every other import from a lower layer to a higher one is a violation.
2. **List the violations** with file and line. Show the list to the user.
   For each one, the user decides: allowed (it becomes a listed exception with its reason),
   or wrong (it becomes a GitHub issue to fix). Do not fix violations in this plan.
3. **Write `.agents/docs/architecture.md`.** Use `.agents/docs/code-style.md` style rules
   and the house style of the other docs: short sentences, no history. Sections:
   - One section per layer: what belongs there, and what does not.
   - "Dependency direction": the allowed directions, and the allowed exceptions with their reasons.
   - "Where new code goes": how to choose a module for a new helper. When a helper goes to `utils/`
     and when it stays private in the module that uses it.
   - A link to the converters ADR and to the coupling section of the code style doc.
     Do not copy their content.
4. **Write `tests/test_architecture.py`.** It parses `undine/` with `ast`, skips `TYPE_CHECKING` blocks,
   and checks every runtime import against the layer table. The allowed exceptions are a list in the test,
   each with the reason as a comment. No new packages: the test uses only the standard library.
   Follow `.agents/docs/testing.md`.
5. **Link the doc.** Add it to "Detailed guides" in `AGENTS.md`
   and to the list in `.agents/skills/undine-implement/SKILL.md`.

## Done when

- The user has decided every violation from step 2.
- `tests/test_architecture.py` passes, and fails when you add a forbidden import by hand.
- Coverage stays at 100%.
