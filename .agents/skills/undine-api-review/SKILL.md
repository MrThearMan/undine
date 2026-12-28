---
name: undine-api-review
description: Use when reviewing a change for breaks in Undine's public API.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read `.agents/docs/public-api.md` first. It defines the levels, what counts as breaking,
the signature rules, and the settings rules. The contract and the snapshots are in this directory.
Also read `.agents/docs/library-settings.md` and `.agents/docs/rejected-features.md`.

Work through all the steps, then report.

1. **Run the check** against the merge base: `uv run python manage.py public_api --check --base <merge-base>`.
   - Each contract error is a `must fix` finding.
   - Snapshots that differ from the code are a `must fix` finding: the change needs `just api`.
2. **Rate the Python API changes.** The check prints one result per name:
   - `breaking`: a `must fix` finding.
   - `release-note`: a break of semi-public API. Rate it with "Review by level".
   - `safe`: no finding.
   - `review`: a changed annotation or a changed kind of member. Decide it with the type rows of "Signature changes".
3. **Rate the other snapshot diffs.**
   - `settings.txt`: rate a changed default by the kind of the setting in `[kinds]` of the contract.
     Rate renames and removals with "Review settings".
   - `commands.txt` and `entry-points.txt`: a removed or renamed command, flag or entry point is `must fix`.
     A new one gets no finding.
4. **Check the justification** of each `must fix` break. Find it in the linked issue or the pull request description
   (`gh pr view`). With no pull request, ask the user. A break without a justification stays `must fix`.
   For each break, give a non-breaking option in the finding: a new parameter with the old default,
   a new name with the old one kept, or a setting. A justified break stays `must fix` when such an option exists.
5. **Check the contract entries** that the change adds or moves.
   - A new public entry needs a reason to be public, from "What is public". A new semi-public entry needs a reason
     from "Semi-public". A new internal entry in the public scope needs a reason to be internal.
   - A public or semi-public callable that Undine calls and users supply needs an `[overridden]` entry.
   - A new module under `undine/` or `pytest_undine/` that users import is a `must fix` finding
     until `[modules]` lists it. Find new modules with `git diff --name-status --diff-filter=A <merge-base>`.
6. **Review the schema shape.** The snapshots do not cover it.
   - A changed or removed SDL assertion in `tests/`, such as `str(SomeType) == cleandoc(...)`, is a shape change
     of public API. Rate it with "What counts as breaking".
   - For a change in the paths that `.agents/docs/schema-shape.md` lists under "What decides the shape" and "Traps",
     find the test that asserts the affected SDL. A shape change that no test shows is a `must fix` finding.
7. **Review wire behavior** against the GraphQL over HTTP, GraphQL over WebSocket and GraphQL over SSE standards.
   The snapshots do not cover it.
8. **Check new settings and features.** A new setting must follow `library-settings.md`.
   A feature that `rejected-features.md` rejects is a `must fix`, unless the change gives a new reason.
