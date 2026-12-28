"""Tests for Mermaid and PlantUML diagram parsing."""

from __future__ import annotations

import unittest

from markdown_analysis_mcp.diagram_parser import parse_diagram


class DiagramParserTests(unittest.TestCase):
    def test_mermaid_flowchart(self) -> None:
        src = (
            "flowchart TD\n"
            "    A[ログイン要求] --> B[認証処理]\n"
            "    B --> C{認証成功?}\n"
            "    C -->|Yes| D[トークン発行]\n"
            "    C -->|No| E[エラー応答]\n"
        )
        diag = parse_diagram(
            file_path="doc/design/auth.md",
            file_hash="abc123def456",
            section_id="sec-0001",
            language="mermaid",
            source=src,
            start_line=10,
            end_line=16,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "flowchart")
        self.assertIn("ログイン要求", diag.elements)
        self.assertIn("トークン発行", diag.elements)
        self.assertEqual(len(diag.relations), 4)
        self.assertEqual(diag.relations[2]["label"], "Yes")

    def test_mermaid_sequence(self) -> None:
        src = (
            "sequenceDiagram\n"
            "    participant U as User\n"
            "    participant S as Server\n"
            "    U->>S: Login\n"
            "    S-->>U: Token\n"
        )
        diag = parse_diagram(
            file_path="doc/design/seq.md",
            file_hash="abc123def456",
            section_id="sec-0002",
            language="mermaid",
            source=src,
            start_line=1,
            end_line=6,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "sequence")
        self.assertEqual(diag.elements, ("User", "Server"))
        self.assertEqual(diag.relations[0]["text"], "Login")

    def test_plantuml_include_not_expanded(self) -> None:
        src = (
            "@startuml\n"
            "!include common.puml\n"
            "Alice -> Bob: Hello\n"
            "@enduml\n"
        )
        diag = parse_diagram(
            file_path="doc/design/puml.md",
            file_hash="abc123def456",
            section_id="sec-0003",
            language="plantuml",
            source=src,
            start_line=1,
            end_line=5,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "sequence")
        self.assertTrue(any("!include" in w for w in diag.warnings))

    def test_plantuml_class_diagram(self) -> None:
        src = (
            "@startuml\n"
            "class User {\n"
            "  +id: str\n"
            "}\n"
            "class Session\n"
            "User --> Session : owns\n"
            "@enduml\n"
        )
        diag = parse_diagram(
            file_path="doc/design/cls.md",
            file_hash="abc123def456",
            section_id="sec-0004",
            language="plantuml",
            source=src,
            start_line=1,
            end_line=8,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "class")
        self.assertIn("User", diag.elements)
        self.assertIn("Session", diag.elements)
        self.assertEqual(diag.relations[0]["label"], "owns")

    def test_unsupported_mermaid_type(self) -> None:
        src = "gantt\n    title Plan\n    section A\n    Task :a1, 2026-01-01, 3d\n"
        diag = parse_diagram(
            file_path="doc/plan.md",
            file_hash="abc123def456",
            section_id="sec-0005",
            language="mermaid",
            source=src,
            start_line=1,
            end_line=5,
        )
        self.assertEqual(diag.parse_status, "unsupported")
        self.assertEqual(diag.diagram_type, "gantt")
        self.assertEqual(diag.to_output("source")["source"], src)


if __name__ == "__main__":
    unittest.main()
