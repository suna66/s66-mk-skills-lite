"""Tests for analyze_docs, constraints outside fences, pagination, budgets, and config defaults."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from markdown_analysis_mcp.config import AppConfig, ProjectConfig, SearchConfig, TokensConfig
from markdown_analysis_mcp.server import MarkdownAnalysisService
from markdown_analysis_mcp.token_budget import estimate_json_tokens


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
                "パスワードの平文保存は禁止する。\n"
                "```python\n"
                "# must not appear as constraint\n"
                "```\n",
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
            # Fenced code comments must not be extracted as constraints.
            self.assertFalse(
                any("must not appear" in str(c["text"]) for c in analysis["constraints"])
            )
            self.assertEqual(
                analysis["summary"]["returned_constraints"], len(analysis["constraints"])
            )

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

    def test_analyze_docs_cursor_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = root / "spec.md"
            lines = ["# Rules\n"] + [
                f"- REQ-RULE-{i:03d}: Item {i} must be validated strictly within 10 seconds.\n"
                for i in range(1, 35)
            ]
            doc.write_text("".join(lines), encoding="utf-8")
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))

            page1 = svc.analyze_docs(
                query="REQ-RULE",
                paths=["."],
                analysis=["related_sections", "constraints"],
                max_tokens=250,
            )
            self.assertEqual(page1["status"], "ok")
            self.assertTrue(page1["truncated"])
            self.assertIsNotNone(page1["next_cursor"])

            page2 = svc.analyze_docs(
                query="REQ-RULE",
                paths=["."],
                analysis=["related_sections", "constraints"],
                max_tokens=250,
                cursor=str(page1["next_cursor"]),
            )
            self.assertEqual(page2["status"], "ok")
            self.assertGreater(len(page2["constraints"]), 0)

            bad = svc.analyze_docs(query="REQ-RULE", cursor="bad-cursor")
            self.assertEqual(bad["status"], "error")

    def test_get_section_enforces_budget_with_large_diagrams(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = ["# Flow\n", "Intro text.\n"]
            for i in range(6):
                lines.append("```mermaid\nflowchart TD\n")
                for j in range(15):
                    lines.append(f"    N{i}_{j}[Node Label {i}-{j}] --> N{i}_{j+1}[Next {i}-{j+1}]\n")
                lines.append("```\n")
            (root / "flow.md").write_text("".join(lines), encoding="utf-8")
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))
            search = svc.search_docs("Flow", paths=["."])
            sec_id = str(search["results"][0]["section_id"])

            res = svc.get_section("flow.md", sec_id, max_tokens=300, diagram_detail="source")
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["truncated"])
            self.assertLessEqual(estimate_json_tokens(res), 340)

    def test_config_defaults_used_when_args_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").write_text("# Alpha\nREQ-ALPHA-001 exact match only\n", encoding="utf-8")
            cfg = AppConfig(
                project=ProjectConfig(root=root),
                search=SearchConfig(default_mode="exact"),
                tokens=TokensConfig(default_mode="standard"),
            )
            svc = MarkdownAnalysisService(cfg)
            res = svc.search_docs("REQ-ALPHA-001")
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["results"][0]["requirement_ids"], ["REQ-ALPHA-001"])


if __name__ == "__main__":
    unittest.main()
