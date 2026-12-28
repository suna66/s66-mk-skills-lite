"""Tests for analyze_docs and stale section detection in MarkdownAnalysisService."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from markdown_analysis_mcp.config import AppConfig, ProjectConfig
from markdown_analysis_mcp.server import MarkdownAnalysisService


class AnalyzerTests(unittest.TestCase):
    def test_analyze_docs_and_get_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = root / "doc" / "spec" / "auth.md"
            design = root / "doc" / "design" / "auth.md"
            spec.parent.mkdir(parents=True)
            design.parent.mkdir(parents=True)
            spec.write_text(
                "# 認証要件\n"
                "REQ-AUTH-003 認証トークンの有効期限は30分以内とする。\n"
                "パスワードの平文保存は禁止する。\n",
                encoding="utf-8",
            )
            design.write_text(
                "# 認証設計\n"
                "仕様参照: [認証要件](../spec/auth.md)\n\n"
                "```mermaid\n"
                "flowchart TD\n"
                "    A[要求] --> B[検証]\n"
                "```\n",
                encoding="utf-8",
            )

            cfg = AppConfig(project=ProjectConfig(root=root))
            svc = MarkdownAnalysisService(cfg)

            analysis = svc.analyze_docs(
                query="REQ-AUTH-003",
                paths=["doc"],
                analysis=["related_sections", "references", "constraints", "diagrams"],
                max_depth=2,
            )
            self.assertEqual(analysis["status"], "ok")
            self.assertGreaterEqual(len(analysis["sections"]), 1)
            self.assertGreaterEqual(len(analysis["constraints"]), 1)

            sec_info = analysis["sections"][0]
            fetched = svc.get_section(sec_info["file"], sec_info["section_id"])
            self.assertEqual(fetched["status"], "ok")
            self.assertIn("REQ-AUTH-003", fetched["section"]["content"])

            # Mutate the file and confirm old section_id is flagged as stale.
            spec.write_text(
                "# 認証要件\nREQ-AUTH-003 更新済み内容。\n",
                encoding="utf-8",
            )
            stale = svc.get_section(sec_info["file"], sec_info["section_id"])
            self.assertEqual(stale["status"], "stale_section_id")


if __name__ == "__main__":
    unittest.main()
