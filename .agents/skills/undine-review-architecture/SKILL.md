---
name: undine-review-architecture
description: Use when reviewing where code goes in Undine's layers and how strongly modules couple.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read:

- `.agents/docs/architecture.md`
- `.agents/docs/coupling.md`
- Every ADR in `.agents/adr/`

Check each new or moved function, class and module:

- Its logic is in the right layer.
- A helper is in the module that "Where new code goes" names.
- Its coupling has the strength that "Choosing strength" asks for. It is not too strong and not too loose.

Leave import direction to the tests. They check it.
