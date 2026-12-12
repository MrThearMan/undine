# Factory config for undine

The factory engine lives in agent-remote (`~/Projects/agent-remote`, plans `.agents/plans/factory-*.md`).
It works on any project that has `.agents/factory.json` on its base branch.
This plan writes that file for undine, and the other things a factory run needs from the project.

## Depends on

- `review-skills.md` writes the `reviews` key of `.agents/factory.json`. This plan adds the other keys.
  If that plan is not done, write the file without `reviews`.

## The config file

The engine reads these keys. The shape is the contract with agent-remote,
see `factory-overview.md` in agent-remote. Change both together.

```json
{
  "baseBranch": "main",
  "readyLabels": ["ready to start", "agent ready"],
  "slots": 1,
  "maxRounds": 4,
  "implementSkill": "undine-implement",
  "reviewSkill": "undine-review",
  "gate": [
    { "name": "lint", "run": "uv run prek run --all-files" },
    { "name": "mypy", "run": "uv run mypy ." },
    { "name": "tests", "run": "uv run coverage run -m pytest . && uv run coverage report --fail-under=100" },
    { "name": "async tests", "run": "ASYNC=true uv run pytest .", "paths": ["undine/**", "tests/**"] },
    { "name": "mypy plugin tests", "run": "uv run python manage.py generate_test_mypy_yml --silent && RUN_MYPY_TESTS=1 uv run pytest tests/test_mypy/cases", "paths": ["mypy_undine/**", "tests/test_mypy/**", "undine/**"] }
  ],
  "reviews": []
}
```

- `readyLabels`: an issue needs all of them to enter the queue.
  `ready to start` is synced from issue dependencies by `.github/scripts/ready_issues.py`.
  The user sets `agent ready` by hand.
- `slots`: how many runs can be open at once. A run holds its slot until its pull request
  is merged or closed. A run that waits for the user holds its own slot and no other.
- `gate`: commands that must pass in the worktree before the reviews start and before the pull request opens.
  A command with `paths` runs only when a changed file matches. Every command runs from the worktree root
  with `bash -c`. A gate that leaves the tree changed fails, because lint fixed something
  that the implementer must commit.
- `implementSkill`: the engine tells the implementer to use this skill.
- `reviewSkill`: the skill a person runs. The engine does not use it.

## The work

1. **Check the gate on `main`.** Run each `gate` command in a clean worktree of `origin/main`.
   Each must pass. Coverage must be 100% with `--fail-under=100`.
   If a command fails on `main`, stop and tell the user. Do not loosen the gate.
   Check that `ASYNC=true` is how the async test run is switched on (see the `test-async` job in
   `.github/workflows/test.yml` and the test settings).
2. **Write `.agents/factory.json`** with the keys above. Keep `reviews` from `review-skills.md`.
3. **Write `.worktreesetup`.** agent-remote runs this executable file in each new worktree,
   with the main checkout path as its one argument. A new worktree has no virtualenv,
   so the gate fails without it. Content:

   ```bash
   #!/usr/bin/env bash
   set -euo pipefail
   uv sync --locked --all-extras --all-groups
   ```

   Make it executable and commit it. What it makes (`.venv/`) is already ignored by git.
4. **Labels.** The engine uses these labels. Ask the user before you create them with `gh label create`:

   | Label | Set by | Meaning |
   |---|---|---|
   | `agent ready` | The user | The issue is refined and the factory may take it. |
   | `agent: working` | The engine | A run works on the issue. |
   | `agent: needs human` | The engine | The run waits for the user. The status comment says why. |
   | `agent: ready for review` | The engine | The pull request is green and every comment has an answer. |

5. **Document it.** Add a short "Factory" section to `AGENTS.md`: what `.agents/factory.json` is,
   and that the factory takes issues with both ready labels.

## Done when

- Every gate command passes on `origin/main` in a fresh worktree made by agent-remote.
- `.worktreesetup` makes a working virtualenv in a new worktree.
- The labels exist, after the user said yes.
