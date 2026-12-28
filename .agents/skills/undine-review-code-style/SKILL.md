---
name: undine-review-code-style
description: Use when reviewing Python code for the code style rules.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read `.agents/docs/code-style.md`.

Apply every rule in it to the changed code. Look hardest at:

- Comments that say nothing that the code does not say.
- Helpers that do more than one thing and should be split.
- Names.
- Function, class and module structure.
