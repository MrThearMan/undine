---
name: undine-review-tests
description: Use when reviewing tests, and test coverage of a change.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read `.agents/docs/testing.md`.

- Apply every rule in it to the changed tests.
- Check that tests cover every changed line and branch. Measure it as "Coverage" says.
  A changed line or branch without coverage is a `must fix`.
