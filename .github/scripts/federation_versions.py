# ruff: noqa: INP001
"""
Compare the Apollo Federation versions and directives that Undine supports with the newest stable Apollo Router release.

Apollo Router (Rust) defines the federation spec versions. The JS 'apollographql/federation' repository lags behind it.
Prereleases are skipped, so only versions that users can run in production are reported.
Directives are checked separately, since Apollo can add a directive to a version that already exists.
Needs the GitHub CLI ('gh').

Usage:
    python .github/scripts/federation_versions.py            # Print the newer versions and missing directives.
    python .github/scripts/federation_versions.py --create   # Also open an issue for each of them.
    python .github/scripts/federation_versions.py --create --dry-run
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROUTER_REPOSITORY = "apollographql/router"
SPEC_DEFINITION_PATH = "apollo-federation/src/link/federation_spec_definition.rs"
CHANGELOG_PATH = "apollo-federation/CHANGELOG.md"
SUPPORTED_VERSIONS_PATH = Path(__file__).parents[2] / "undine" / "federation" / "version.py"
SUPPORTED_VERSIONS_NAME = "SUPPORTED_FEDERATION_VERSIONS"
SUPPORTED_DIRECTIVES_PATH = Path(__file__).parents[2] / "undine" / "federation" / "directives.py"
# '@extends' is only for Federation 1 subgraphs. Federation 2 subgraphs use 'extend type' or nothing.
IGNORED_DIRECTIVES = frozenset({"extends"})
ISSUE_LABELS = ("feature", "area: federation")

SPEC_DEFINITION_PATTERN = re.compile(
    r"FederationSpecDefinition::new\(\s*Version\s*\{\s*major:\s*(?P<major>\d+),\s*minor:\s*(?P<minor>\d+)",
)
DIRECTIVE_NAME_PATTERN = re.compile(
    r"FEDERATION_\w+_DIRECTIVE_NAME_IN_SPEC:\s*Name\s*=\s*name!\(\"(?P<name>\w+)\"\)",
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


def get_spec_definition_source(tag: str) -> str:
    return gh(
        "api",
        f"repos/{ROUTER_REPOSITORY}/contents/{SPEC_DEFINITION_PATH}?ref={tag}",
        "--header",
        "Accept: application/vnd.github.raw",
    )


def get_router_versions(source: str, tag: str) -> list[str]:
    matches = SPEC_DEFINITION_PATTERN.finditer(source)
    versions = {f"{match['major']}.{match['minor']}" for match in matches}
    if not versions:
        # Fail loudly, so that a moved or rewritten file in the router does not hide new versions.
        msg = f"No federation versions found in '{SPEC_DEFINITION_PATH}' at '{tag}'."
        raise SystemExit(msg)

    return sorted(versions, key=parse_version)


def get_router_directives(source: str, tag: str) -> list[str]:
    matches = DIRECTIVE_NAME_PATTERN.finditer(source)
    directives = {match["name"] for match in matches}
    if not directives:
        msg = f"No federation directives found in '{SPEC_DEFINITION_PATH}' at '{tag}'."
        raise SystemExit(msg)

    return sorted(directives)


def get_supported_directives() -> set[str]:
    # The 'schema_name' class keyword of each directive class is its name in the schema.
    module = ast.parse(SUPPORTED_DIRECTIVES_PATH.read_text(encoding="utf-8"))
    class_keywords = (keyword for node in module.body if isinstance(node, ast.ClassDef) for keyword in node.keywords)
    return {
        keyword.value.value
        for keyword in class_keywords
        if keyword.arg == "schema_name" and isinstance(keyword.value, ast.Constant)
    }


def get_missing_directives(supported: set[str], available: list[str]) -> list[str]:
    return [name for name in available if name not in supported and name not in IGNORED_DIRECTIVES]


def get_newer_versions(supported: list[str], available: list[str]) -> list[str]:
    newest_supported = parse_version(supported[-1])
    return [version for version in available if parse_version(version) > newest_supported]


@dataclass
class NewIssue:
    title: str
    body: str


def version_issue(version: str, tag: str) -> NewIssue:
    spec_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{SPEC_DEFINITION_PATH}"
    changelog_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{CHANGELOG_PATH}"
    body = (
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
    return NewIssue(title=f"Support Apollo Federation v{version}", body=body)


def directive_issue(directive: str, tag: str) -> NewIssue:
    spec_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{SPEC_DEFINITION_PATH}"
    changelog_url = f"https://github.com/{ROUTER_REPOSITORY}/blob/{tag}/{CHANGELOG_PATH}"
    body = (
        f"Apollo Router [`{tag}`](https://github.com/{ROUTER_REPOSITORY}/releases/tag/{tag}) "
        f"has the Apollo Federation `@{directive}` directive, but Undine does not.\n"
        f"\n"
        f"- Spec definitions: [{SPEC_DEFINITION_PATH}]({spec_url})\n"
        f"- Changes: [{CHANGELOG_PATH}]({changelog_url})\n"
        f"\n"
        f"To support it, add the directive to `undine/federation/directives.py` "
        f"with the federation version that it needs.\n"
        f"\n"
        f"This issue was opened by the `Federation versions` workflow.\n"
    )
    return NewIssue(title=f"Support the Apollo Federation @{directive} directive", body=body)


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


def create_issues(repo: str, issues: list[NewIssue], *, dry_run: bool) -> None:
    for issue in issues:
        if issue_exists(repo, issue.title):
            print(f"Issue exists: {issue.title}")  # noqa: T201
            continue

        print(f"Create issue: {issue.title}")  # noqa: T201
        if dry_run:
            continue

        args = ["issue", "create", "--repo", repo, "--title", issue.title, "--body", issue.body]
        for label in ISSUE_LABELS:
            args += ["--label", label]
        gh(*args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--create", action="store_true", help="Open an issue for each newer version.")
    parser.add_argument("--dry-run", action="store_true", help="With --create, print the changes only.")
    args = parser.parse_args()

    tag = get_latest_router_release()
    source = get_spec_definition_source(tag)

    supported_versions = get_supported_versions()
    available_versions = get_router_versions(source, tag)
    newer_versions = get_newer_versions(supported_versions, available_versions)

    supported_directives = get_supported_directives()
    available_directives = get_router_directives(source, tag)
    missing_directives = get_missing_directives(supported_directives, available_directives)

    newest_supported = supported_versions[-1]
    newest_available = available_versions[-1]
    print(f"Undine supports up to v{newest_supported}. Apollo Router {tag} supports up to v{newest_available}.")  # noqa: T201
    print_list("Newer federation versions:", [f"v{version}" for version in newer_versions])
    print_list("Missing federation directives:", [f"@{directive}" for directive in missing_directives])

    if not args.create:
        return

    issues = [version_issue(version, tag) for version in newer_versions]
    issues += [directive_issue(directive, tag) for directive in missing_directives]
    repo = get_repo()
    create_issues(repo, issues, dry_run=args.dry_run)


def print_list(header: str, items: list[str]) -> None:
    if not items:
        print(f"{header} none")  # noqa: T201
        return

    print(header)  # noqa: T201
    for item in items:
        print(f"  {item}")  # noqa: T201


if __name__ == "__main__":
    main()
