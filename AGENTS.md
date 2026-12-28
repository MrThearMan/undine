# Instructions for Agents

A batteries-included GraphQL library for Django.

## Before you start any task

- Always run `just help` to see the available commands.
- Always read the domain language index: [`CONTEXT.md`](./CONTEXT.md).

## Detailed guides

Load these on demand when it matches what you're doing:

- [Code style](.agents/docs/code-style.md): Writing any code in any way.
- [Coupling](.agents/docs/coupling.md): Adding a function, a parameter or a dependency between modules
- [Django ORM traps](.agents/docs/orm.md): Writing code that queries the database
- [Architecture](.agents/docs/architecture.md): Adding a module, moving code, or changing an import in `undine/`
- [Testing](.agents/docs/testing.md): Writing and running tests under `tests/`
- [Mypy tests](.agents/docs/mypy-tests.md): Writing and running cases under `tests/test_mypy/`
- [Mypy plugin development](.agents/docs/mypy-plugin-development.md): Working on the Undine mypy plugin
- [Documentation style](.agents/docs/documentation.md): Writing pages under `docs/`
- [Library settings](.agents/docs/library-settings.md): Editing `undine/settings.py`
- [Rejected features](.agents/docs/rejected-features.md): Proposing a feature, or checking why one was rejected
- [Public API](.agents/docs/public-api.md): Reviewing a change, or changing anything users import, override, configure or call
- [Schema shape](.agents/docs/schema-shape.md): Changing anything that can alter the generated GraphQL schema
