# Type check the codebase in CI

CI runs tests (`.github/workflows/test.yml`) and lint (pre-commit.ci with ruff).
CI does not type check the codebase. The `test-mypy` job only tests the mypy plugin.
The factory needs CI to check types, so that a green PR means "tests, lint and types pass".

## What is known

Checked on 12.12.26 at `5992ae0`:

- `uv run mypy .` in the main checkout passes: "Success: no issues found in 241 source files".
- The mypy config is in `mypy.ini`. `.gitignore` ignores it (`/mypy.ini`), so CI has no config.
- `mypy.ini` sets `python_executable` to an absolute local path. That line must not go to CI.
- The rest of `mypy.ini`:

  ```ini
  [mypy]
  plugins = mypy_django_plugin.main, mypy_undine
  exclude = (?x)(
      tests/.*
      | docs/.*
    )

  [mypy.plugins.django-stubs]
  django_settings_module = example_project.project.settings

  [mypy-debug_toolbar.*]
  ignore_missing_imports = True
  ```

- mypy reads the first config file it finds: `mypy.ini`, then `.mypy.ini`, then `pyproject.toml`.
  So the local `mypy.ini` still wins on the user's machine. The two configs can drift apart.
  The user decides later whether to delete the local file.

## The work

1. Add `[tool.mypy]`, `[tool.django-stubs]` and the `debug_toolbar.*` override to `pyproject.toml`.
   Copy the values above. Do not add `python_executable`.
2. Check the config without the local file: run mypy with `--config-file pyproject.toml`.
   It must pass with the same file count.
3. Add a `mypy` job to `.github/workflows/test.yml`. Copy the setup steps of the `test-mypy` job
   (checkout, setup-python 3.14, setup-uv, `uv sync --locked --all-extras --all-groups`).
   Then run `uv run --no-sync mypy .`.
4. Add the same concurrency group as `test-mypy`.

## Done when

- `uv run mypy --config-file pyproject.toml .` passes locally.
- The new job passes on the pull request.
