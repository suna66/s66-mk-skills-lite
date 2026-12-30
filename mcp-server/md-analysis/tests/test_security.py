"""Security tests for root confinement, exclusions, symlinks, and file size limits."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from markdown_analysis_mcp.config import AppConfig, ProjectConfig, SecurityConfig
from markdown_analysis_mcp.indexer import DocumentIndex


class SecurityTests(unittest.TestCase):
    def test_blocks_traversal_and_absolute_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            root.mkdir()
            index = DocumentIndex(AppConfig(project=ProjectConfig(root=root)))

            with self.assertRaises(ValueError):
                index.resolve_safe_path("../outside.md")
            with self.assertRaises(ValueError):
                index.resolve_safe_path("doc/../../outside.md")
            with self.assertRaises(ValueError):
                index.resolve_safe_path(str((Path(tmp) / "outside.md").resolve()))
            with self.assertRaises(ValueError):
                index.resolve_safe_path("doc/ok.md\x00.txt")

    def test_excludes_hidden_files_hidden_dirs_and_node_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "doc").mkdir()
            (root / "v1.2").mkdir()
            (root / ".git").mkdir()
            (root / ".github").mkdir()
            (root / ".agents").mkdir()
            (root / ".serena" / "memories").mkdir(parents=True)
            (root / "node_modules").mkdir()
            (root / ".mcp" / "md-analysis" / ".venv" / "site-packages").mkdir(parents=True)
            (root / "tools" / "sub" / ".venv").mkdir(parents=True)
            (root / "doc" / "spec.md").write_text("# OK\n", encoding="utf-8")
            (root / "v1.2" / "notes.md").write_text("# Dotted non-hidden dir OK\n", encoding="utf-8")
            (root / "doc" / ".hidden.md").write_text("# No\n", encoding="utf-8")
            (root / ".git" / "ignored.md").write_text("# No\n", encoding="utf-8")
            (root / ".github" / "copilot-instructions.md").write_text("# No\n", encoding="utf-8")
            (root / ".agents" / "rule.md").write_text("# No\n", encoding="utf-8")
            (root / ".serena" / "memories" / "mem.md").write_text("# No\n", encoding="utf-8")
            (root / "node_modules" / "pkg.md").write_text("# No\n", encoding="utf-8")
            (root / ".mcp" / "md-analysis" / "README.md").write_text("# No\n", encoding="utf-8")
            (root / ".mcp" / "md-analysis" / ".venv" / "site-packages" / "LICENSE.md").write_text(
                "# No\n", encoding="utf-8"
            )
            (root / "tools" / "sub" / ".venv" / "README.md").write_text("# No\n", encoding="utf-8")
            (root / ".env.md").write_text("# Secret\n", encoding="utf-8")

            index = DocumentIndex(AppConfig(project=ProjectConfig(root=root)))
            self.assertEqual(index.iter_files(["."]), ["doc/spec.md", "v1.2/notes.md"])
            with self.assertRaisesRegex(ValueError, "excluded"):
                index.get_document(".serena/memories/mem.md")
            with self.assertRaisesRegex(ValueError, "excluded"):
                index.get_document("doc/.hidden.md")

    def test_blocks_symlinks_directly_and_in_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            root.mkdir()
            outside = Path(tmp) / "outside.md"
            outside.write_text("# Secret\n", encoding="utf-8")
            real = root / "real.md"
            real.write_text("# Real\n", encoding="utf-8")
            link_out = root / "escape.md"
            link_in = root / "alias.md"
            try:
                os.symlink(outside, link_out)
                os.symlink(real, link_in)
            except OSError:
                self.skipTest("symlinks unavailable in this environment")

            index = DocumentIndex(AppConfig(project=ProjectConfig(root=root)))
            self.assertEqual(index.iter_files(["."]), ["real.md"])
            with self.assertRaisesRegex(ValueError, "Symlink"):
                index.get_document("escape.md")
            with self.assertRaisesRegex(ValueError, "Symlink"):
                index.get_document("alias.md")

    def test_enforces_max_file_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big = root / "big.md"
            big.write_text("# Big\n" + ("a" * 2048), encoding="utf-8")
            cfg = AppConfig(
                project=ProjectConfig(root=root),
                security=SecurityConfig(max_file_bytes=1024),
            )
            index = DocumentIndex(cfg)
            with self.assertRaisesRegex(ValueError, "size limit"):
                index.get_document("big.md")

    def test_trailing_slash_and_dir_excludes_block_direct_access(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "secrets" / "nested").mkdir(parents=True)
            (root / "docs").mkdir()
            (root / "secrets" / "keys.md").write_text("# Keys\nsecret\n", encoding="utf-8")
            (root / "secrets" / "nested" / "deep.md").write_text("# Deep\n", encoding="utf-8")
            (root / "docs" / "ok.md").write_text("# OK\n", encoding="utf-8")

            cfg = AppConfig(
                project=ProjectConfig(root=root, exclude=("secrets/",)),
            )
            index = DocumentIndex(cfg)
            self.assertEqual(index.iter_files(["."]), ["docs/ok.md"])
            self.assertEqual(index.iter_files(["secrets"]), [])
            self.assertEqual(index.iter_files(["secrets/keys.md"]), [])
            with self.assertRaisesRegex(ValueError, "excluded"):
                index.get_document("secrets/keys.md")
            with self.assertRaisesRegex(ValueError, "excluded"):
                index.get_document("secrets/nested/deep.md")


if __name__ == "__main__":
    unittest.main()
