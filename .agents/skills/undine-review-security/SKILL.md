---
name: undine-review-security
description: Use when reviewing a change for security problems.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read:

- `.agents/docs/code-style.md`
- `docs/validation-rules.md`

Look for:

- Input without a limit: size, count, depth, complexity or time.
- A missing or skipped permission check.
- Data that leaks into errors, logs or responses: internal details, other users' data, hidden schema parts.
- A validation rule that a new path can go around.
- A break of "Error handling" in `code-style.md`.

For each finding, give the request or input that shows the problem.
