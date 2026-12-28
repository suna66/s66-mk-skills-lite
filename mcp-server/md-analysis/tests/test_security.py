"""Security tests for root confinement, exclusions, and file size limits."""

from __future__ import annotations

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

    def test_excludes_sensitive_directories_and_env_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "doc").mkdir()
            (root / ".git").mkdir()
            (root / "node_modules").mkdir()
            (root / "doc" / "spec.md").write_text("# OK\n", encoding="utf-8")
            (root / ".git" / "ignored.md").write_text("# No\n", encoding="utf-8")
            (root / "node_modules" / "pkg.md").write_text("# No\n", encoding="utf-8")
            (root / ".env.md").write_text("# Secret\n", encoding="utf-8")

            index = DocumentIndex(AppConfig(project=ProjectConfig(root=root)))
            self.assertEqual(index.iter_files(["."]), ["doc/spec.md"])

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


if __name__ == "__main__":
    unittest.main()
