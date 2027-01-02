#!/usr/bin/env python3
"""
Sync Oh My Zsh plugin aliases to curated JSON files.

This script fetches aliases from Oh My Zsh plugins and external sources,
parses them, and saves them as curated JSON files. This ensures versioned,
stable alias collections that don't change unexpectedly.

Usage:
    python scripts/sync_omz.py [--dry-run] [--plugin PLUGIN]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

# Repository paths
REPO_ROOT = Path(__file__).parent.parent
COLLECTIONS_DIR = REPO_ROOT / "collections" / "omz"
MANIFEST_PATH = REPO_ROOT / "manifest.json"

# Oh My Zsh raw base URL template (pinned to resolved commit SHA when available)
OMZ_RAW_BASE_TEMPLATE = "https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/{ref}/plugins"

# Oh My Zsh plugin helper functions that fail outside Oh My Zsh
OMZ_HELPER_PATTERN = re.compile(
    r"(?:^|[^A-Za-z0-9_])"
    r"(git_current_branch|git_main_branch|git_develop_branch"
    r"|_git_log_prettily|_rails_command|_rake_command)"
    r"(?:$|[^A-Za-z0-9_])",
)

# Regex patterns for parsing aliases
ALIAS_PATTERN = re.compile(
    r"""
    ^\s*alias\s+               # 'alias' keyword
    (?P<flags>-[gs]\s+)?       # Optional flags like -g or -s
    (?P<name>[a-zA-Z0-9_-]+)   # Alias name
    \s*=\s*                    # Equals sign
    (?P<quote>['"])            # Opening quote
    (?P<value>.+?)             # Alias value (non-greedy)
    (?P=quote)                 # Matching closing quote
    (?:\s*\#.*)?               # Optional trailing comment
    \s*$                       # End of line
    """,
    re.VERBOSE | re.MULTILINE,
)

# Pattern to extract description from comment above alias
COMMENT_PATTERN = re.compile(r"^\s*#\s*(.+)$")


@dataclass
class ParsedAlias:
    """A parsed alias with optional description and runtime requirements."""

    name: str
    value: str
    description: str | None = None
    is_global: bool = False
    requires: list[str] | None = None


def detect_omz_requirements(value: str) -> list[str]:
    """Detect whether an alias value calls Oh My Zsh plugin helper functions."""
    if OMZ_HELPER_PATTERN.search(value):
        return ["oh-my-zsh"]
    return []


@dataclass
class PluginConfig:
    """Configuration for an OMZ plugin."""

    plugin_id: str
    name: str
    description: str
    category: str
    tags: list[str]


# Plugin configurations matching manifest.json
PLUGINS: list[PluginConfig] = [
    PluginConfig(
        "git",
        "Git (OMZ)",
        "Git aliases from Oh My Zsh",
        "Development",
        ["git", "version-control"],
    ),
    PluginConfig(
        "npm",
        "NPM",
        "NPM package manager aliases",
        "Development",
        ["npm", "node", "javascript"],
    ),
    PluginConfig(
        "yarn",
        "Yarn",
        "Yarn package manager aliases",
        "Development",
        ["yarn", "node", "javascript"],
    ),
    PluginConfig(
        "python",
        "Python",
        "Python development aliases",
        "Development",
        ["python", "py"],
    ),
    PluginConfig(
        "pip",
        "Pip",
        "Python pip package manager aliases",
        "Development",
        ["pip", "python", "packages"],
    ),
    PluginConfig(
        "golang",
        "Go",
        "Go language development aliases",
        "Development",
        ["go", "golang"],
    ),
    PluginConfig(
        "rust",
        "Rust",
        "Rust language development aliases",
        "Development",
        ["rust", "cargo"],
    ),
    PluginConfig(
        "rails",
        "Rails",
        "Ruby on Rails development aliases",
        "Development",
        ["rails", "ruby"],
    ),
    PluginConfig(
        "bundler",
        "Bundler",
        "Ruby Bundler aliases",
        "Development",
        ["bundler", "ruby", "gems"],
    ),
    PluginConfig(
        "docker",
        "Docker",
        "Docker container aliases",
        "DevOps",
        ["docker", "containers"],
    ),
    PluginConfig(
        "docker-compose",
        "Docker Compose",
        "Docker Compose orchestration aliases",
        "DevOps",
        ["docker", "compose", "containers"],
    ),
    PluginConfig(
        "kubectl",
        "Kubernetes",
        "Kubernetes kubectl aliases",
        "DevOps",
        ["kubernetes", "k8s", "kubectl"],
    ),
    PluginConfig(
        "terraform",
        "Terraform",
        "Terraform infrastructure as code aliases",
        "DevOps",
        ["terraform", "infrastructure"],
    ),
    PluginConfig(
        "aws",
        "AWS CLI",
        "Amazon Web Services CLI aliases",
        "DevOps",
        ["aws", "cloud"],
    ),
    PluginConfig(
        "gcloud",
        "Google Cloud",
        "Google Cloud Platform aliases",
        "DevOps",
        ["gcloud", "gcp", "cloud"],
    ),
    PluginConfig(
        "heroku",
        "Heroku",
        "Heroku platform aliases",
        "DevOps",
        ["heroku", "paas"],
    ),
    PluginConfig(
        "brew",
        "Homebrew",
        "Homebrew package manager aliases",
        "System",
        ["brew", "homebrew", "macos"],
    ),
    PluginConfig(
        "macos",
        "macOS",
        "macOS-specific aliases",
        "System",
        ["macos", "osx", "apple"],
    ),
    PluginConfig(
        "systemd",
        "Systemd",
        "Linux systemd service management aliases",
        "System",
        ["systemd", "linux", "services"],
    ),
    PluginConfig(
        "ubuntu",
        "Ubuntu",
        "Ubuntu Linux aliases",
        "System",
        ["ubuntu", "linux", "apt"],
    ),
    PluginConfig(
        "common-aliases",
        "Common Shell",
        "Common shell aliases for everyday use",
        "Utilities",
        ["common", "shell", "general"],
    ),
    PluginConfig(
        "rsync",
        "Rsync",
        "Rsync file synchronization aliases",
        "Utilities",
        ["rsync", "sync", "backup"],
    ),
    PluginConfig(
        "tmux",
        "Tmux",
        "Tmux terminal multiplexer aliases",
        "Utilities",
        ["tmux", "terminal"],
    ),
    PluginConfig(
        "screen",
        "Screen",
        "GNU Screen terminal multiplexer aliases",
        "Utilities",
        ["screen", "terminal"],
    ),
]


def fetch_url(url: str) -> str:
    """Fetch content from a URL."""
    print(f"  Fetching: {url}")
    # URLs are hardcoded to trusted OMZ GitHub sources, not user-controlled
    # nosec B310
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
    with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310 - same as above
        content: bytes = response.read()
        return content.decode("utf-8")


def parse_aliases(content: str) -> list[ParsedAlias]:
    """Parse aliases from shell script content."""
    aliases: list[ParsedAlias] = []
    lines = content.split("\n")

    pending_comment: str | None = None

    for line in lines:
        # Check for comment that might describe the next alias
        comment_match = COMMENT_PATTERN.match(line)
        if comment_match:
            comment_text = comment_match.group(1).strip()
            # Skip shebang, section headers, and other non-description comments
            if not comment_text.startswith("!") and not comment_text.startswith("-"):
                pending_comment = comment_text
            continue

        # Check for alias definition
        alias_match = ALIAS_PATTERN.match(line)
        if alias_match:
            name = alias_match.group("name")
            value = alias_match.group("value")
            flags = alias_match.group("flags") or ""
            is_global = "-g" in flags

            # Clean up the value (unescape quotes)
            value = value.replace("\\'", "'").replace('\\"', '"')
            requires = detect_omz_requirements(value)

            aliases.append(
                ParsedAlias(
                    name=name,
                    value=value,
                    description=pending_comment,
                    is_global=is_global,
                    requires=requires or None,
                )
            )
            pending_comment = None
        else:
            # Reset pending comment if we hit a non-comment, non-alias line
            if line.strip() and not line.strip().startswith("#"):
                pending_comment = None

    return aliases


def fetch_omz_plugin(plugin_id: str, *, ref: str | None = None) -> list[ParsedAlias]:
    """Fetch and parse aliases from an Oh My Zsh plugin at the given git ref."""
    target_ref = ref or "master"
    base_url = OMZ_RAW_BASE_TEMPLATE.format(ref=target_ref)
    url = f"{base_url}/{plugin_id}/{plugin_id}.plugin.zsh"
    try:
        content = fetch_url(url)
        return parse_aliases(content)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
        print(f"  Warning: Failed to fetch {plugin_id}: {e}")
        return []


def create_curated_json(
    plugin: PluginConfig,
    aliases: list[ParsedAlias],
    omz_commit: str | None = None,
) -> dict[str, Any]:
    """Create a curated collection JSON structure."""
    today = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    base_url = "https://github.com/ohmyzsh/ohmyzsh/tree/master/plugins"
    source_url = f"{base_url}/{plugin.plugin_id}"

    return {
        "id": plugin.plugin_id,
        "name": plugin.name,
        "description": plugin.description,
        "version": "1.0.0",
        "syncedAt": today,
        "attribution": {
            "source": "Oh My Zsh",
            "sourceUrl": source_url,
            "license": "MIT",
            "omzCommit": omz_commit,
            "inspirations": [{"name": "Oh My Zsh", "url": source_url}],
        },
        "aliases": [
            {
                "name": a.name,
                "value": a.value,
                **({"description": a.description} if a.description else {}),
                **({"global": True} if a.is_global else {}),
                **({"requires": a.requires} if a.requires else {}),
            }
            for a in aliases
        ],
    }


def get_omz_latest_commit() -> str | None:
    """Get the latest commit SHA from Oh My Zsh master branch."""
    try:
        url = "https://api.github.com/repos/ohmyzsh/ohmyzsh/commits/master"
        headers: dict[str, str] = {
            "User-Agent": "shell-alias-collections/sync_omz.py",
            "Accept": "application/vnd.github.v3+json",
        }
        # Use GitHub token if available (prefer OMZ_GITHUB_TOKEN over GITHUB_TOKEN)
        token = os.environ.get("OMZ_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"token {token}"

        request = urllib.request.Request(url, headers=headers)
        # URL is hardcoded to trusted GitHub API, not user-controlled
        # nosec B310
        # pylint: disable-next=line-too-long  # nosemgrep rule id cannot be wrapped
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - same as above
            content: bytes = response.read()
            data: dict[str, Any] = json.loads(content.decode("utf-8"))
            sha: str = data.get("sha", "")
            return sha[:7]  # Short SHA
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return None


def sync_plugin(
    plugin: PluginConfig,
    *,
    dry_run: bool = False,
    omz_commit: str | None = None,
) -> int | None:
    """Sync a single OMZ plugin to a curated JSON file and return its alias count."""
    print(f"\nSyncing: {plugin.name} ({plugin.plugin_id})")

    aliases = fetch_omz_plugin(plugin.plugin_id, ref=omz_commit)
    if not aliases:
        print(f"  No aliases found for {plugin.plugin_id}")
        return None

    print(f"  Found {len(aliases)} aliases")

    collection = create_curated_json(plugin, aliases, omz_commit)

    if dry_run:
        print(f"  [DRY RUN] Would write to collections/omz/{plugin.plugin_id}.json")
        return len(aliases)

    # Ensure output directory exists
    COLLECTIONS_DIR.mkdir(parents=True, exist_ok=True)

    output_path = COLLECTIONS_DIR / f"{plugin.plugin_id}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(collection, f, indent=2)
        f.write("\n")

    print(f"  Wrote: {output_path.relative_to(REPO_ROOT)}")
    return len(aliases)


def _resolve_alias_count(
    col_id: str | None,
    source: dict[str, Any],
    repo_root: Path,
    synced_counts: dict[str, int] | None,
) -> int | None:
    """Resolve the alias count for a synced collection from planned counts or disk."""
    if synced_counts is not None and col_id in synced_counts:
        return synced_counts[col_id]
    col_file = repo_root / source["path"]
    if not col_file.exists():
        return None
    col_data = json.loads(col_file.read_text(encoding="utf-8"))
    return len(col_data.get("aliases", []))


def update_manifest(
    synced_plugins: Sequence[str],
    *,
    dry_run: bool = False,
    manifest_path: Path = MANIFEST_PATH,
    repo_root: Path = REPO_ROOT,
    synced_counts: dict[str, int] | None = None,
) -> int:
    """Update manifest.json sources and aliasCount for synced plugins."""
    print("\nUpdating manifest.json...")

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    updated_count = 0
    for collection in manifest["collections"]:
        source = collection.get("source", {})
        col_id = collection.get("id")
        plugin_id = source.get("pluginId") or col_id
        changed = False

        if source.get("type") == "omz-plugin" and plugin_id in synced_plugins:
            collection["source"] = {
                "type": "curated",
                "path": f"collections/omz/{plugin_id}.json",
            }
            source = collection["source"]
            changed = True

        if source.get("type") == "curated" and col_id in synced_plugins:
            new_count = _resolve_alias_count(col_id, source, repo_root, synced_counts)
            if new_count is not None and collection.get("aliasCount") != new_count:
                collection["aliasCount"] = new_count
                changed = True

        if changed:
            updated_count += 1
            print(f"  Updated: {collection['id']} (aliasCount={collection.get('aliasCount')})")

    if dry_run:
        print(f"  [DRY RUN] Would update {updated_count} collections in manifest.json")
        return updated_count

    if updated_count == 0:
        print("  No collections were modified, skipping manifest update")
        return 0

    manifest["lastUpdated"] = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    print(f"  Updated {updated_count} collection(s) in manifest.json")
    return updated_count


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Sync Oh My Zsh plugins to curated JSON files",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument(
        "--plugin",
        type=str,
        help="Sync only a specific plugin (by plugin_id)",
    )
    parser.add_argument(
        "--no-manifest",
        action="store_true",
        help="Skip updating manifest.json",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("Oh My Zsh Plugin Sync")
    print("=" * 60)

    if args.dry_run:
        print("\n[DRY RUN MODE - No changes will be made]\n")

    # Get OMZ commit for attribution
    omz_commit = get_omz_latest_commit()
    if omz_commit:
        print(f"Oh My Zsh commit: {omz_commit}")

    # Filter plugins if specific one requested
    plugins_to_sync = PLUGINS
    if args.plugin:
        plugins_to_sync = [p for p in PLUGINS if p.plugin_id == args.plugin]
        if not plugins_to_sync:
            print(f"Error: Unknown plugin '{args.plugin}'")
            print(f"Available plugins: {', '.join(p.plugin_id for p in PLUGINS)}")
            sys.exit(1)

    # Sync plugins
    synced: list[str] = []
    synced_counts: dict[str, int] = {}
    for plugin in plugins_to_sync:
        alias_count = sync_plugin(plugin, dry_run=args.dry_run, omz_commit=omz_commit)
        if alias_count is not None:
            synced.append(plugin.plugin_id)
            synced_counts[plugin.plugin_id] = alias_count

    # Update manifest
    if synced and not args.no_manifest:
        update_manifest(synced, dry_run=args.dry_run, synced_counts=synced_counts)

    print("\n" + "=" * 60)
    print(f"Synced {len(synced)} of {len(plugins_to_sync)} plugins")
    print("=" * 60)


if __name__ == "__main__":
    main()
