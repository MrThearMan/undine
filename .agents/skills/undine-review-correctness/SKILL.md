---
name: undine-review-correctness
description: Use when reviewing a change for bugs.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read the changed files in full, and the code that they call and that calls them.

Look for bugs. For each bug, give the input or state that causes it and the wrong result.
Flag only real problems. A bug that you cannot give an input for is not a finding.
