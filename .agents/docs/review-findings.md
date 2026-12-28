# Review findings

Every `undine-review-*` skill and `undine-api-review` follow this doc. It says what a review looks at, how to rate a finding,
and how to report the findings.

## Target

The target is the first match in this list:

1. Anything the caller said, such as a commit range, a branch, a pull request or a path.
   Compare a branch with its merge base on `main`.
2. Uncommitted changes, in the working tree or the staging area.
3. Committed changes on this branch, up to its merge base on `main`.

If nothing matches, stop and ask the user what to review.

Read the changed files in full, not only the diff.

## Severity

- `must fix`: a bug, a break of a rule in `.agents/docs/`, a breaking change of public
  or semi-public API that the issue does not ask for, or a changed line that tests do not cover.
- `should fix`: a clear improvement inside the scope of the change.
- `nit`: taste.

Flag a break of the docs even when the codebase has a precedent for it.
The goal is to align the code with the docs.

## Output

Number each finding (`#1`, `#2`, `#3`, ...). Do not use sub-headings like `1.1.` or `1.a.`.
State one issue per finding, and give its severity.
Link to the file and line when the finding applies to a specific location.
For a bug, give the input or state that causes it and the wrong result, and what to do instead.
Order findings by importance, most important first. Do not add a summary at the end.

## Clean tree

A review reads code and reports. It does not change code.
To measure something, write a throwaway test, run it, and delete it before the review ends.
The working tree must be as it was at the start.
For a pull request that is not checked out, the code that runs is not the code under review.
Write "not measured" on such a finding instead.
