---
name: undine-review-mypy-plugin
description: Use when reviewing a change to the Undine mypy plugin or its test cases.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read:

- `.agents/docs/mypy-plugin-development.md`
- `.agents/docs/mypy-tests.md`

- Apply every rule in them to the changed code and cases.
- Each changed behavior of the plugin needs a test case in `tests/test_mypy/`. Without one, it is a `must fix`.
