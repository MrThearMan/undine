---
name: undine-write-docs
description: Use when writing or editing the user docs under `docs/`.
---

Read `.agents/docs/documentation.md`. Every rule in it applies to what you write.

1. **Find the page.** Find the page in `nav` of `zensical.toml` that teaches the topic.
   Make a new page only for a new topic area. Add it to `nav` in teaching order.
2. **Find the place.** Put the new text where the page's teaching order needs it.
   Change every section whose text the change makes wrong, also on other pages.
   Search `docs/` for the names that the change touches.
3. **Write.** Follow the pattern in `documentation.md`: brief prose, snippet, output.
   Give each snippet a file in the page's snippet directory.
4. **Check the examples against the code.** Snippets are not tested. Run each new or changed snippet
   with a throwaway script, and delete the script after. Copy each `graphql` output block from what the code prints,
   not from memory.
5. **Build.** Run `just docs-build`. The step is done when it has no warnings and no errors.
