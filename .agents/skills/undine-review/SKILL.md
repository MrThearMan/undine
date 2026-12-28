---
name: undine-review
description: Use before reviewing any code.
---

1. Find the target as `.agents/docs/review-findings.md` says.
2. List the changed files of the target. Pick every review in `reviews` of [`reviews.json`](reviews.json)
   that has a glob that matches a changed file. Match as Node's `path.matchesGlob` does:
   `**` matches any number of directories, but not a name that starts with a dot.
   Pick `undine-review-issue-fidelity` only when the user names an issue.
3. Tell the user which reviews you picked.
4. Run each picked skill on the same target, one at a time.
5. Put the findings of all reviews in one list, as "Output" in `review-findings.md` says.
   Bugs come first, then the rest by severity. Drop a finding that another review already gave.
