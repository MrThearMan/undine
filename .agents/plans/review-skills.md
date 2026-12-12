# Review skills

The factory runs agentic reviews before it opens a pull request. Each review is a skill that
looks at one concern, so a reviewer reads only the docs for that concern.
Some reviews run on every change. Others run only when certain paths change.
The user can also run all of them by hand with `undine-review`.

Today `.agents/skills/undine-review/SKILL.md` is one general review against
`code-style.md` and `testing.md`. This plan splits it into focused skills, adds a shared findings
format, and adds a path map that picks the skills for a change.

The model for this is `tilavarauspalvelu-core`: `.agents/skills/code-review` splits by area and
calls `backend-review` and `backend-orm-review`.

## Depends on

- `architecture-doc.md`: `review-architecture` reads `.agents/docs/architecture.md`.
- `public-api-tiers.md`: `review-public-api` reads `.agents/docs/public-api.md`.

If one of them is not done, write the skill, and make it read the doc when it exists.
Do not invent the doc's content in the skill.

## The findings format

Write `.agents/docs/review-findings.md`. Every review skill links it. It defines:

**Severity.** Three levels:

- `must fix`: a bug, a break of a rule in the docs, a breaking change of tier 1 or 2 API
  that the issue does not ask for, or code that tests do not cover.
- `should fix`: a clear improvement inside the scope of the change.
- `nit`: taste. The factory never loops on a `nit`.

A reviewer flags a break of the docs even when the codebase has a precedent for it.
The goal is to align the code with the docs.

**Two outputs.** The caller says which one it wants.

- For a person: a numbered markdown list (`#1`, `#2`, ...), most important first, one issue per finding,
  with a link to file and line. No summary at the end. This is what `undine-review` does today.
- For the factory: one fenced `json` block at the end of the final message, in this shape:

  ```json
  {
    "review": "review-correctness",
    "findings": [
      {
        "severity": "must fix",
        "file": "undine/query.py",
        "line": 120,
        "title": "One sentence that names the problem.",
        "detail": "Why it is a problem. For a bug, the input or state that causes it and the wrong result.",
        "suggestion": "What to do instead."
      }
    ],
    "notes": "Text for the pull request description, or an empty string."
  }
  ```

  `file` and `line` can be `null` for a finding about the whole change. An empty `findings` list means
  the review found nothing. The factory gives each finding its id. Reviewers do not.

**Rejected findings.** The factory can pass the findings that the implementer rejected in earlier rounds,
each with the reason. Do not raise a rejected finding again unless you have a new argument.
Put the new argument in `detail`.

**Reviewers do not change code.** A reviewer can write a throwaway test to measure something.
It must delete the file before it ends. The tree must be as clean as it was at the start.

## The skills

Each skill is `.agents/skills/<name>/SKILL.md`. Each one says, in this order: how to find the target
(same order as `undine-review` today), which docs to read, what to check, and a link to
`.agents/docs/review-findings.md` for the output. Keep each skill short. The rules live in the docs,
not in the skills.

| Skill | Checks | Reads |
|---|---|---|
| `review-issue-fidelity` | The change does what the issue asks. The issue is not law, but its idea must be kept. Every difference from the issue is listed in `notes`. A difference without a reason is a `should fix`. A lost idea is a `must fix`. | The issue and its comments, with `gh issue view <n> --comments` |
| `review-correctness` | Bugs. Give the input that causes each one. | The changed files in full, and the code they call |
| `review-code-style` | Comments that say nothing, helpers that should be split, names, function and module structure. | `code-style.md` |
| `review-architecture` | Logic in the wrong layer, a helper in the wrong module, coupling that is too strong or too loose. Import direction is the test's job, not this review's. | `architecture.md`, the coupling section of `code-style.md`, the converters ADR |
| `review-tests` | Tests follow the rules, and cover every changed line and branch. | `testing.md` |
| `review-async` | Sync and async paths stay equal: same behavior, same errors, same hooks. A sync change without its async twin is a `must fix`. | `docs/async.md` |
| `review-optimizer` | N+1 queries and wrong prefetches. Measure with a throwaway test when a finding depends on the query count. | `docs/optimizer.md`, `.agents/domain/execution-and-infrastructure.md` |
| `review-public-api` | Breaking changes by tier. For each break, a non-breaking option. | `public-api.md`, `library-settings.md`, `rejected-features.md` |
| `review-docs` | The change is explained in `docs/`. A new feature or setting has a page or a section. Snippets still match the code. | `documentation.md` |
| `review-mypy-plugin` | The plugin follows its rules and has test cases. | `mypy-plugin-development.md`, `mypy-tests.md` |
| `review-security` | Input limits, permission checks, data that leaks into errors or logs, validation rules. | `code-style.md` "Error handling", `docs/validation-rules.md` |

`review-security` checks error handling against the code style doc, so read that section only.

## The path map

Write `.agents/factory.json` with a `reviews` key. `factory-config.md` adds the other keys
to the same file. A review runs when any changed file matches any of its globs.
Globs use `**` for any number of directories.

```json
{
  "reviews": [
    { "skill": "review-issue-fidelity", "paths": ["**"] },
    { "skill": "review-correctness", "paths": ["undine/**", "mypy_undine/**"] },
    { "skill": "review-code-style", "paths": ["**/*.py"] },
    { "skill": "review-architecture", "paths": ["undine/**"] },
    { "skill": "review-tests", "paths": ["undine/**", "mypy_undine/**", "tests/**"] },
    { "skill": "review-async", "paths": [
      "undine/execution.py", "undine/hooks.py", "undine/typing.py", "undine/dataloaders.py",
      "undine/subscriptions.py", "undine/brokers.py", "undine/resolvers/**", "undine/http/**",
      "undine/integrations/channels.py", "undine/federation/entities.py",
      "undine/parsers/parse_graphql_params.py", "undine/utils/pre_mutation.py",
      "undine/utils/graphql/websocket.py", "undine/utils/graphql/multipart_mixed.py",
      "undine/utils/graphql/server_sent_events/**"
    ] },
    { "skill": "review-optimizer", "paths": [
      "undine/optimizer/**", "undine/resolvers/**", "undine/relay/**", "undine/pagination.py",
      "undine/filtering.py", "undine/ordering.py", "undine/calculation.py", "undine/query.py",
      "undine/dataloaders.py", "undine/utils/model_utils.py"
    ] },
    { "skill": "review-public-api", "paths": ["undine/**"] },
    { "skill": "review-docs", "paths": ["undine/**", "docs/**"] },
    { "skill": "review-mypy-plugin", "paths": ["mypy_undine/**", "tests/test_mypy/**"] },
    { "skill": "review-security", "paths": [
      "undine/http/**", "undine/persisted_documents/**", "undine/hooks.py", "undine/settings.py",
      "undine/exceptions.py", "undine/utils/validators.py", "undine/utils/graphql/validation_rules/**",
      "undine/utils/graphql/redaction.py", "undine/utils/graphql/introspection.py",
      "undine/utils/graphql/error_unions.py", "undine/utils/graphql/websocket.py",
      "undine/integrations/channels.py", "undine/resolvers/query/limits.py",
      "undine/converters/impl/convert_to_*_complexity.py"
    ] }
  ]
}
```

The async and optimizer lists come from the files that have `async def` and from the
`area:` globs in `.github/labeler.yml` on 12.12.26. Check them again when you start.

## `undine-review`

Rewrite `.agents/skills/undine-review/SKILL.md` as the entry point for a person:

1. Find the target, as today.
2. List the changed files. Pick the skills from `.agents/factory.json` `reviews`.
   `review-issue-fidelity` runs only when the user names an issue.
3. Run each picked skill for the same target. Collect all findings in one list for a person.
   Bugs first, then the rest by severity.

## Done when

- Every skill in the table exists, and each links `review-findings.md`.
- `undine-review` on a real branch picks the expected skills and gives one list.
- One skill asked for the factory output gives valid JSON in the shape above.
  Check it with `python -m json.tool`.
