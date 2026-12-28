"""Tests for Markdown link resolution and bounded reference traversal."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from markdown_analysis_mcp.config import AppConfig, ProjectConfig
from markdown_analysis_mcp.indexer import DocumentIndex
from markdown_analysis_mcp.references import collect_references, resolve_markdown_link


class ReferenceTests(unittest.TestCase):
    def test_depth_limited_reference_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "doc" / "a.md"
            b = root / "doc" / "b.md"
            c = root / "doc" / "c.md"
            a.parent.mkdir(parents=True)
            a.write_text("# A\nSee [B](./b.md) and [outside](../../secret.md)\n", encoding="utf-8")
            b.write_text("# B\nSee [C](./c.md)\n", encoding="utf-8")
            c.write_text("# C\nSee [A](./a.md)\n", encoding="utf-8")

            index = DocumentIndex(AppConfig(project=ProjectConfig(root=root)))
            self.assertEqual(resolve_markdown_link(index, "doc/a.md", "./b.md"), "doc/b.md")
            self.assertIsNone(resolve_markdown_link(index, "doc/a.md", "../../secret.md"))

            doc_a = index.get_document("doc/a.md")
            refs_d1, visited_d1 = collect_references(index, [doc_a], max_depth=1)
            self.assertIn("doc/b.md", visited_d1)
            self.assertNotIn("doc/c.md", visited_d1)
            self.assertTrue(any(r.get("resolved_file") == "doc/b.md" for r in refs_d1))

            _, visited_d2 = collect_references(index, [doc_a], max_depth=2)
            self.assertIn("doc/c.md", visited_d2)


if __name__ == "__main__":
    unittest.main()
