---
name: undine-review-issue-fidelity
description: Use when reviewing whether a change does what its GitHub issue asks.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read the issue and its comments with `gh issue view <number> --comments`.
If the caller did not name an issue, stop and ask for it.

Check that the change keeps the idea of the issue. The issue is not law. The implementer can find a better way.

- A lost idea of the issue is a `must fix`.
- A difference without a reason is a `should fix`.
- Before the findings, list every difference from the issue, each with its reason.
