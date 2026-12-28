# ruff: noqa: INP001
"""
Compare the Apollo Federation versions that Undine supports with the newest stable Apollo Router release.

Apollo Router (Rust) defines the federation spec versions. The JS 'apollographql/federation' repository lags behind it.
Prereleases are skipped, so only versions that users can run in production are reported.
Needs the GitHub CLI ('gh').

Usage:
    python .github/scripts/federation_versions.py            # Print the newer versions.
    python .github/scripts/federation_versions.py --create   # Also open an issue for each newer version.
    python .github/scripts/federation_versions.py --create --dry-run
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
from pathlib import Path

ROUTER_REPOSITORY = "apollographql/router"
SPEC_DEFINITION_PATH = "apollo-federation/src/link/federation_spec_definition.rs"
CHANGELOG_PATH = "apollo-federation/CHANGELOG.md"
SUPPORTED_VERSIONS_PATH = Path(__file__).parents[2] / "undine" / "federation" / "version.py"
SUPPORTED_VERSIONS_NAME = "SUPPORTED_FEDERATION_VERSIONS"
ISSUE_LABELS = ("feature", "area: federation")

SPEC_DEFINITION_PATTERN = re.compile(
    r"FederationSpecDefinition::new\(\s*Version\s*\{\s*major:\s*(?P<major>\d+),\s*minor:\s*(?P<minor>\d+)",
)


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout  # noqa: S603,S607


def get_repo() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        repo = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    return repo.strip()


def parse_version(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def get_supported_versions() -> list[str]:
    # Parse the source instead of importing it, since importing 'undine' needs Django settings.
    module = ast.parse(SUPPORTED_VERSIONS_PATH.read_text(encoding="utf-8"))
    for node in module.body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        if node.target.id == SUPPORTED_VERSIONS_NAME and node.value is not None:
            versions = ast.literal_eval(node.value)
            return sorted(versions, key=parse_version)

    msg = f"'{SUPPORTED_VERSIONS_NAME}' not found in '{SUPPORTED_VERSIONS_PATH}'."
    raise SystemExit(msg)


def get_latest_router_release() -> str:
    # The 'latest' release excludes prereleases and drafts.
    return gh("api", f"repos/{ROUTER_REPOSITORY}/releases/latest", "--jq", ".tag_name").strip()


def get_router_versions(tag: str) -> list[str]:
    source = gh(
        "api",
        f"repos/{ROUTER_REPOSITORY}/contents/{SPEC_DEFINITION_PATH}?ref={tag}",
        "--header",
        "Accept: application/vnd.github.raw",
    )
    matches = SPEC_DEFINITION_PATTERN.finditer(source)
    versions = {f"{match['major']}.{match['minor']}" for match in matches}
    if not versions:
        # Fail loudly, so that a moved or rewritten file in the router does not hide new versions.
        msg = f"No federation versions found in '{SPEC_DEFINITION_PATH}' at '{tag}'."
        raise SystemExit(msg)

    return sorted(versions, key=parse_version)


def get_newer_versions(supported: list[str], available: list[str]) -> list[str]:
    newest_supported = parse_version(supported[-1])
    return [version for version in available if parse_version(version) > newest_supported]


def issue_title(version: str) -> str:
    return f"Support Apollo Federation v{version}"


def issue_exists(repo: str, title: str) -> bool:
    # Search all states, so that an issue closed as "not planned" is not opened again.
    output = gh(
        "issue",
        "list",
        "--repo",
        repo,
        "--state",
        "all",
        "--search",
        f'"{title}" in:title',
        "--json",
        "title",
    )
    issues = json.loads(output)
    return any(issue["title"] == title for issue in issues)


def issue_body(version: str, tag: str) -> str:
    spec_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{SPEC_DEFINITION_PATH}"
    changelog_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{CHANGELOG_PATH}"
    return (
        f"Apollo Router [`{tag}`](https://github.com/{ROUTER_REPOSITORY}/releases/tag/{tag}) "
        f"supports Apollo Federation `v{version}`, but Undine does not.\n"
        f"\n"
        f"- Spec definitions: [{SPEC_DEFINITION_PATH}]({spec_url})\n"
        f"- Changes: [{CHANGELOG_PATH}]({changelog_url})\n"
        f"\n"
        f"To support it, add the version to `SUPPORTED_FEDERATION_VERSIONS` in `undine/federation/version.py`, "
        f"add its new directives, and update the default `FEDERATION_VERSION` setting.\n"
        f"\n"
        f"This issue was opened by the `Federation versions` workflow.\n"
    )


def create_issues(repo: str, versions: list[str], tag: str, *, dry_run: bool) -> None:
    for version in versions:
        title = issue_title(version)
        if issue_exists(repo, title):
            print(f"Issue exists: {title}")  # noqa: T201
            continue

        print(f"Create issue: {title}")  # noqa: T201
        if dry_run:
            continue

        args = ["issue", "create", "--repo", repo, "--title", title, "--body", issue_body(version, tag)]
        for label in ISSUE_LABELS:
            args += ["--label", label]
        gh(*args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--create", action="store_true", help="Open an issue for each newer version.")
    parser.add_argument("--dry-run", action="store_true", help="With --create, print the changes only.")
    args = parser.parse_args()

    supported = get_supported_versions()
    tag = get_latest_router_release()
    available = get_router_versions(tag)
    newer = get_newer_versions(supported, available)

    print(f"Undine supports up to v{supported[-1]}. Apollo Router {tag} supports up to v{available[-1]}.")  # noqa: T201
    if not newer:
        print("No newer federation versions.")  # noqa: T201
        return

    print("Newer federation versions:")  # noqa: T201
    for version in newer:
        print(f"  v{version}")  # noqa: T201

    if args.create:
        repo = get_repo()
        create_issues(repo, newer, tag, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
