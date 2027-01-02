"""Unit tests for scripts/sync_omz.py and CI collection validators."""

from __future__ import annotations

import json
import subprocess  # nosec B404 - invokes trusted local CI validator scripts in tests
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import sync_omz  # noqa: E402  # pylint: disable=wrong-import-position,import-error


class SyncOmzTestCase(unittest.TestCase):
    """Verify alias parsing, OMZ helper detection, JSON generation, and manifest updates."""

    def test_parse_aliases_captures_comments_globals_and_omz_helpers(self) -> None:
        """Parse comments, global flags, and Oh My Zsh helper requirements."""
        sample = "\n".join(
            [
                "# Pull current branch with rebase",
                "alias ggpur='git pull --rebase origin $(git_current_branch)'",
                "alias -g H='| head'",
                "alias ga='git add'",
                "alias rails='_rails_command'",
            ]
        )
        parsed = sync_omz.parse_aliases(sample)
        self.assertEqual([a.name for a in parsed], ["ggpur", "H", "ga", "rails"])
        self.assertEqual(parsed[0].description, "Pull current branch with rebase")
        self.assertEqual(parsed[0].requires, ["oh-my-zsh"])
        self.assertTrue(parsed[1].is_global)
        self.assertIsNone(parsed[1].requires)
        self.assertIsNone(parsed[2].requires)
        self.assertEqual(parsed[3].requires, ["oh-my-zsh"])

    def test_create_curated_json_emits_compatible_attribution_and_requires(self) -> None:
        """Emit both OMZ attribution metadata and backwards-compatible inspirations."""
        plugin = sync_omz.PluginConfig("git", "Git (OMZ)", "Git aliases", "Development", ["git"])
        aliases = [
            sync_omz.ParsedAlias("ga", "git add"),
            sync_omz.ParsedAlias(
                "gcm",
                "git checkout $(git_main_branch)",
                requires=["oh-my-zsh"],
            ),
        ]
        result = sync_omz.create_curated_json(plugin, aliases, omz_commit="abc1234")
        attr = result["attribution"]
        expected_url = "https://github.com/ohmyzsh/ohmyzsh/tree/master/plugins/git"
        self.assertEqual(attr["source"], "Oh My Zsh")
        self.assertEqual(attr["omzCommit"], "abc1234")
        self.assertEqual(
            attr["inspirations"],
            [{"name": "Oh My Zsh", "url": expected_url}],
        )
        self.assertNotIn("requires", result["aliases"][0])
        self.assertEqual(result["aliases"][1]["requires"], ["oh-my-zsh"])

    def test_update_manifest_refreshes_alias_count_for_curated_entries(self) -> None:
        """Refresh aliasCount on already-curated manifest collections."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            omz_dir = root / "collections" / "omz"
            omz_dir.mkdir(parents=True)
            col_payload = {
                "id": "git",
                "aliases": [
                    {"name": "g", "value": "git"},
                    {"name": "ga", "value": "git add"},
                ],
            }
            (omz_dir / "git.json").write_text(json.dumps(col_payload), encoding="utf-8")
            manifest_path = root / "manifest.json"
            manifest_payload = {
                "version": "1.5.0",
                "lastUpdated": "2026-01-01",
                "collections": [
                    {
                        "id": "git",
                        "name": "Git (OMZ)",
                        "description": "Git aliases",
                        "category": "Development",
                        "aliasCount": 1,
                        "source": {"type": "curated", "path": "collections/omz/git.json"},
                    }
                ],
                "categories": [],
                "sources": {},
            }
            manifest_path.write_text(json.dumps(manifest_payload), encoding="utf-8")
            updated = sync_omz.update_manifest(
                ["git"],
                manifest_path=manifest_path,
                repo_root=root,
            )
            self.assertEqual(updated, 1)
            reloaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(reloaded["collections"][0]["aliasCount"], 2)

    def test_ci_validators_pass_on_repository(self) -> None:
        """Verify all three CI validator scripts pass on the current repository."""
        scripts = (
            "scripts/ci/validate-json-syntax.sh",
            "scripts/ci/validate-manifest-structure.sh",
            "scripts/ci/validate-collection-files.sh",
        )
        for script in scripts:
            proc = subprocess.run(  # nosec B603 - fixed local script path, shell=False
                [str(REPO_ROOT / script)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                msg=f"{script} failed:\n{proc.stdout}\n{proc.stderr}",
            )

    def test_validate_collection_rejects_omz_errors_and_control_chars(self) -> None:
        """Reject removed Simple Icons synonyms and control characters in OMZ collections."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts_dir = root / "scripts" / "ci"
            scripts_dir.mkdir(parents=True)
            for script in ("validate-manifest-structure.sh", "validate-collection-files.sh"):
                src = REPO_ROOT / "scripts" / "ci" / script
                target = scripts_dir / script
                target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
                target.chmod(0o755)
            omz_dir = root / "collections" / "omz"
            omz_dir.mkdir(parents=True)
            manifest_data = {
                "version": "1.5.0",
                "lastUpdated": "2027-01-02",
                "iconSynonyms": {"aws": "amazonaws"},
                "collections": [
                    {
                        "id": "git",
                        "name": "Git",
                        "description": "Git aliases",
                        "category": "Development",
                        "aliasCount": 1,
                        "source": {"type": "curated", "path": "collections/omz/git.json"},
                    }
                ],
                "categories": [{"id": "Development", "name": "Development", "order": 1}],
                "sources": {},
            }
            (root / "manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")
            omz_url = "https://github.com/ohmyzsh/ohmyzsh/tree/master/plugins/git"
            col_data = {
                "id": "git",
                "name": "Git",
                "description": "Git aliases",
                "version": "1.0.0",
                "attribution": {
                    "source": "Oh My Zsh",
                    "sourceUrl": omz_url,
                    "license": "MIT",
                    "inspirations": [{"name": "Oh My Zsh", "url": omz_url}],
                },
                "aliases": [{"name": "bad", "value": "echo hi\nrm -rf /"}],
            }
            (omz_dir / "git.json").write_text(json.dumps(col_data), encoding="utf-8")

            manifest_proc = subprocess.run(  # nosec B603 - fixed local script path, shell=False
                [str(scripts_dir / "validate-manifest-structure.sh")],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(manifest_proc.returncode, 0)
            self.assertIn("amazonaws", manifest_proc.stderr)

            col_proc = subprocess.run(  # nosec B603 - fixed local script path, shell=False
                [str(scripts_dir / "validate-collection-files.sh")],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(col_proc.returncode, 0)
            self.assertIn("invalid value", col_proc.stderr)


if __name__ == "__main__":
    unittest.main()
