---
name: undine-review-docs
description: Use when reviewing whether a change is explained in the user docs.
---

Find the target and report the findings as `.agents/docs/review-findings.md` says.

Read `.agents/docs/documentation.md`.

- A new feature or a new setting needs a page or a section in `docs/`. Without one, it is a `must fix`.
- A changed behavior needs the docs that explain it to change too. Search `docs/` for the names
  that the change touches. A page that is now wrong is a `must fix`.
- Snippets are not tested. Each snippet that uses changed code must still run and do what the page says.
  Each `graphql` output block must match what the code prints. Check them with a throwaway script.
- Apply every rule in `documentation.md` to the changed pages.
- Run `just docs-build`. A warning or an error is a `must fix`.
