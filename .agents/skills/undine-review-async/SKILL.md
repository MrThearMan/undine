---
name: undine-review-async
description: Use when reviewing a change to code that has both sync and async paths.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read `docs/async.md`.

For each changed sync function, find its async twin, and the other way around.
The twins have the same behavior, raise the same errors, and run the same hooks in the same order.

- A change to one twin without the same change to the other is a `must fix`.
- A new sync path without an async path is a `must fix`, unless the docs say that it is sync only.
- Check that the tests cover both twins.
