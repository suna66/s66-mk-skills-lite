#!/usr/bin/env python3
"""Unit and Git integration tests for scripts/pack_diff.py."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "pack_diff.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("pack_diff", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pack_diff"] = mod
    spec.loader.exec_module(mod)
    return mod


pack_diff = _load_module()


def _git(root: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr}")


class PackDiffTests(unittest.TestCase):
    def test_git_working_tree_filtering_chg_alignment_and_section_excerpt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(root, "init", "-b", "main")
            _git(root, "config", "user.email", "test@example.com")
            _git(root, "config", "user.name", "Test User")

            (root / ".gitignore").write_text("/.chg/\n/.runner/\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
            (root / "package-lock.json").write_text('{"lockfileVersion": 3}\n', encoding="utf-8")
            (root / "docs" / "design").mkdir(parents=True)
            (root / "docs" / "design" / "auth.md").write_text(
                "# Auth\n\n## Overview\nGeneral info.\n\n## MFA\nRequire 6-digit TOTP.\n\n## Audit\nLog events.\n",
                encoding="utf-8",
            )
            (root / "docs" / "spec").mkdir(parents=True)
            (root / "docs" / "spec" / "mfa.md").write_text("# MFA Ticket\n\n## Goal\nAdd MFA.\n", encoding="utf-8")
            _git(root, "add", ".")
            _git(root, "commit", "-m", "initial")

            # Modify tracked source + lockfile (should be excluded) + add untracked file with secret-like value
            (root / "src" / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
            (root / "package-lock.json").write_text('{"lockfileVersion": 3, "noise": true}\n', encoding="utf-8")
            (root / "src" / "new_mod.py").write_text(
                "TOKEN = 'ghp_1234567890abcdefghijklmnopqrstuv'\n", encoding="utf-8"
            )
            (root / ".env").write_text("DB_PASS=should-never-appear\n", encoding="utf-8")

            # Active .chg/ checklist with one done (referencing app.py & missing.py) and one open
            (root / ".chg").mkdir()
            (root / ".chg" / "20261231-mfa.md").write_text(
                "# Design Change Checklist: MFA\n\n"
                "- source_spec: docs/spec/mfa.md\n"
                "- target_design: docs/design/auth.md#mfa\n\n"
                "## Changes to Implement\n"
                "- [x] Update greeter — files: src/app.py, src/missing.py\n"
                "- [ ] Add TOTP check\n",
                encoding="utf-8",
            )

            output = pack_diff.pack_context(
                root,
                git_range=None,
                chg_arg=None,
                max_diff_lines=200,
                max_file_lines=60,
                no_git=False,
            )

            self.assertIn("mode: git working tree", output)
            self.assertIn("package-lock.json (lockfile)", output)
            self.assertIn(".env (untracked, sensitive)", output)
            self.assertNotIn("should-never-appear", output)
            self.assertNotIn('"noise": true', output)
            self.assertIn("src/app.py", output)
            self.assertIn("src/new_mod.py", output)
            self.assertIn("<REDACTED_GH_TOKEN>", output)
            self.assertNotIn("ghp_1234567890", output)
            self.assertIn("secret_alerts", output)
            # .chg/ alignment cross-checks
            self.assertIn("1/2 checked", output)
            self.assertIn("Add TOTP check", output)
            self.assertIn("src/missing.py", output)
            self.assertIn("alignment_warn", output)
            self.assertIn("alignment_note", output)
            # Section-specific design excerpt (#mfa only, not ## Audit)
            self.assertIn("Require 6-digit TOTP.", output)
            self.assertNotIn("Log events.", output)

    def test_non_git_mode_packs_chg_and_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".chg").mkdir()
            (root / ".chg" / "20261231-tool.md").write_text(
                "# Checklist\n- source_spec: none\n- target_design: none\n- [ ] Build CLI\n",
                encoding="utf-8",
            )
            output = pack_diff.pack_context(
                root,
                git_range=None,
                chg_arg=None,
                max_diff_lines=100,
                max_file_lines=40,
                no_git=True,
            )
            self.assertIn("mode: non-git", output)
            self.assertIn("0/1 checked", output)
            self.assertIn("Build CLI", output)

    def test_staged_and_unstaged_same_file_emitted_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(root, "init", "-b", "main")
            _git(root, "config", "user.email", "test@example.com")
            _git(root, "config", "user.name", "Test User")
            (root / "mod.py").write_text("a = 1\n", encoding="utf-8")
            _git(root, "add", "mod.py")
            _git(root, "commit", "-m", "init")

            # Stage one edit, then make another unstaged edit to the same file
            (root / "mod.py").write_text("a = 2\n", encoding="utf-8")
            _git(root, "add", "mod.py")
            (root / "mod.py").write_text("a = 3\n", encoding="utf-8")

            output = pack_diff.pack_context(
                root,
                git_range=None,
                chg_arg=None,
                max_diff_lines=200,
                max_file_lines=60,
                no_git=False,
            )
            self.assertEqual(output.count("### mod.py"), 1)
            self.assertIn("+a = 3", output)


if __name__ == "__main__":
    unittest.main()
