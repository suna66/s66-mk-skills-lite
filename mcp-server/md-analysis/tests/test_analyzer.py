"""Tests for analyze_docs, constraints outside fences, pagination, budgets, and config defaults."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

from markdown_analysis_mcp.config import AppConfig, ProjectConfig, SearchConfig, TokensConfig, _as_int
from markdown_analysis_mcp.server import MarkdownAnalysisService, create_mcp_server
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

    def test_zero_hit_analyze_does_not_dump_unrelated_diagrams(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "billing.md").write_text(
                "# Billing\n```mermaid\nflowchart TD\n    A[Start] --> B[End]\n```\n",
                encoding="utf-8",
            )
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))
            res = svc.analyze_docs("nonexistent_term_xyz", analysis=["related_sections", "diagrams"])
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["sections"], [])
            self.assertEqual(res["diagrams"], [])
            self.assertEqual(res["summary"]["diagrams_found"], 0)

    def test_oversized_single_diagram_respects_analyze_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = ["# HugeFlow\n", "KeywordMatch\n", "```mermaid\nflowchart TD\n"]
            for i in range(120):
                lines.append(f"    N{i}[Long Node Label Description {i}] --> N{i+1}[Next {i+1}]\n")
            lines.append("```\n")
            (root / "huge.md").write_text("".join(lines), encoding="utf-8")
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))
            res = svc.analyze_docs(
                "KeywordMatch",
                analysis=["diagrams"],
                diagram_detail="source",
                max_tokens=300,
            )
            self.assertEqual(res["status"], "ok")
            self.assertEqual(len(res["diagrams"]), 1)
            self.assertLessEqual(estimate_json_tokens(res), 360)

    def test_invalid_max_tokens_returns_error_and_bool_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").write_text("# A\nbody\n", encoding="utf-8")
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))
            sec_id = str(svc.search_docs("A")["results"][0]["section_id"])
            for res in (
                svc.search_docs("A", max_tokens="abc"),  # type: ignore[arg-type]
                svc.search_docs("A", max_tokens=True),  # type: ignore[arg-type]
                svc.get_section("a.md", sec_id, max_tokens="abc"),  # type: ignore[arg-type]
                svc.analyze_docs("A", max_tokens="abc"),  # type: ignore[arg-type]
            ):
                self.assertEqual(res["status"], "error")
                self.assertIn("max_tokens", str(res["error"]).lower())
            self.assertEqual(_as_int(True, 8000, minimum=200), 8000)
            self.assertEqual(_as_int(False, 8000, minimum=200), 8000)

    def test_get_section_does_not_repeat_diagrams_on_subsequent_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paragraphs = "\n\n".join(f"Paragraph {i}: " + ("word " * 25) for i in range(12))
            (root / "long.md").write_text(
                "# Long\n```mermaid\nflowchart TD\n    A[Start] --> B[End]\n```\n\n" + paragraphs + "\n",
                encoding="utf-8",
            )
            svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=root)))
            sec_id = str(svc.search_docs("Long")["results"][0]["section_id"])
            page1 = svc.get_section("long.md", sec_id, max_tokens=300, diagram_detail="structure")
            self.assertEqual(page1["status"], "ok")
            self.assertEqual(len(page1["diagrams"]), 1)
            self.assertIsNotNone(page1["next_cursor"])

            page2 = svc.get_section(
                "long.md",
                sec_id,
                max_tokens=300,
                diagram_detail="structure",
                cursor=str(page1["next_cursor"]),
            )
            self.assertEqual(page2["status"], "ok")
            self.assertEqual(page2["diagrams"], [])

    def test_create_mcp_server_uses_mcp_v2_mcpserver(self) -> None:
        registered: list[str] = []

        class _FakeMCPServer:
            def __init__(self, name: str) -> None:
                self.name = name

            def tool(self):
                def _decorator(fn):
                    registered.append(fn.__name__)
                    return fn

                return _decorator

        mcp_mod = types.ModuleType("mcp")
        mcp_srv = types.ModuleType("mcp.server")
        mcp_srv.MCPServer = _FakeMCPServer  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"mcp": mcp_mod, "mcp.server": mcp_srv}):
            with tempfile.TemporaryDirectory() as tmp:
                svc = MarkdownAnalysisService(AppConfig(project=ProjectConfig(root=Path(tmp))))
                server = create_mcp_server(svc)
                self.assertEqual(server.name, "markdown-analysis")
                self.assertEqual(registered, ["search_docs", "get_section", "analyze_docs"])


if __name__ == "__main__":
    unittest.main()
