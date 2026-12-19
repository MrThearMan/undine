from __future__ import annotations

import json
import sys
from inspect import cleandoc
from pathlib import Path
from typing import TYPE_CHECKING, Any

from django.core.management.base import BaseCommand

if TYPE_CHECKING:
    from django.core.management import CommandParser


class Command(BaseCommand):
    help = "Set up local config files (pyrightconfig.json, pytest.ini)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--claude", action="store_true", default=False, help="Create symlinks for Claude")

    def handle(self, *args: Any, **options: Any) -> None:
        root = Path(__file__).resolve().parents[4]
        venv = Path(sys.prefix)

        self.setup_pyrightconfig(root, venv)
        self.setup_pytest_ini(root)

        if options["claude"]:
            self.setup_claude(root)

    def setup_pyrightconfig(self, root: Path, venv: Path) -> None:
        path = root / "pyrightconfig.json"
        data = {"venvPath": str(venv.parent), "venv": venv.name}
        path.write_text(json.dumps(data, indent=4) + "\n")
        self.stdout.write(f"Created {path}")

    def setup_pytest_ini(self, root: Path) -> None:
        path = root / "pytest.ini"
        if path.exists():
            self.stdout.write(f"{path} already exists, skipping")
            return

        path.write_text(
            cleandoc(
                """
                [pytest]
                DJANGO_SETTINGS_MODULE = example_project.project.settings
                asyncio_mode = auto
                asyncio_default_fixture_loop_scope = function
                # Keep in sync with "filterwarnings" in pyproject.toml.
                filterwarnings =
                    error
                    ignore:Module globals; __loader__ != __spec__\\.loader:DeprecationWarning:linecache

                addopts = --no-migrations --reuse-db
                # addopts = --reuse-db
                # addopts = --create-db --reuse-db
                """
            )
            + "\n"
        )
        self.stdout.write(f"Created {path}")

    def setup_claude(self, root: Path) -> None:
        claude_ms_path = root / "CLAUDE.md"
        if not claude_ms_path.exists():
            agents_md_path = root / "AGENTS.md"
            claude_ms_path.symlink_to(agents_md_path)

        dot_claude_path = root / ".claude"
        if not dot_claude_path.exists():
            dot_agents_path = root / ".agents"
            dot_claude_path.symlink_to(dot_agents_path)
