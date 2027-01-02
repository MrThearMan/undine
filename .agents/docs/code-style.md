# Code style

## General

- Use functions designed for formatting strings instead of hand-rolling them, e.g. `urllib.parse.urlencode` to build query strings.
- Accept what the formatter and linter want. Do not revert an autofix for any reason. If you disagree, you are likely assuming something about the environment that is not true.
- Never use inline imports unless absolutely necessary. Don't assume it's needed before hitting an actual error.

## Readability

- Use unabbreviated names for classes, functions, and variables.
- Assign class instances and function return values to variables before passing them as arguments or using them in comparisons.
- Split long method chains (4+ steps) into multiple lines with intermediate variables or create a helper function.
- Split long comprehensions into multiple lines. Use generator expressions for intermediate results.

## Code comments

- Never comment what the code clearly says. If a reader gets it from the code in a few seconds, delete the comment.
- Only add one when the code is complex or surprising without context. Say why, not what.
- State a thing once. Two copies of one note drift apart, and then one of them is a lie.
- A comment that implies something the code no longer does is worse than no comment at all.
- Inline comments, block comments, standard docstrings, and attribute docstrings all count as comments.
- Exception: Docstrings in the public interface of the library, where they are used to teach the user how to use the library.
- Never add module docstrings, even in the public interface.

## Function structure

- Make all function arguments keyword-only when there are more than 3 of them (excluding self in methods), or when any two arguments share the same type.
- Do not return tuples. Either split into separate functions called by the parent, or return a structured object like a dataclass, NamedTuple or TypedDict.

## Class structure

- Prefer functions over classes.
- Prefer dataclasses over plain classes.
- Use composition and dependency injection instead of inheritance and mixins.

## Module structure

- Inside a module, put the names in this order: public, then semi-public, then internal.
  The [Public API](public-api.md) levels decide this, not the leading underscore. A name without a leading underscore
  can still be internal.
- Prefer deep modules: small interface, deep implementation. A few methods with simple params hiding complex logic behind them.
- Avoid shallow modules: large interface with many methods that just pass through to thin implementation. When designing, ask: can I reduce the number of methods? Can I simplify the parameters? Can I hide more complexity inside?

## Error handling

- Never raise built-in or third-party exceptions manually. Always create a custom exception instead.
- Never put a caught built-in or third-party exception's message into a custom exception or HTTP response that reaches the client. It may expose internal implementation details. Log the full exception server-side then raise or return a fixed, safe message instead.
- Use the shared `logger` from `undine/core/logging.py` instead of creating a per-module logger.
