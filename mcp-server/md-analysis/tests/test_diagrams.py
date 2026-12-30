"""Tests for Mermaid and PlantUML diagram parsing."""

from __future__ import annotations

import unittest

from markdown_analysis_mcp.diagram_parser import parse_diagram


class DiagramParserTests(unittest.TestCase):
    def test_mermaid_flowchart_chains_and_end_prefix_node(self) -> None:
        src = (
            "flowchart TD\n"
            "    A[ログイン要求] --> B[認証処理] --> C{認証成功?}\n"
            "    C -->|Yes| D[トークン発行]\n"
            "    C -->|No| endNode[エラー応答]\n"
            "    endNode --> finish[終了]\n"
            "    class D highlight\n"
            "end\n"
        )
        diag = parse_diagram(
            file_path="doc/design/auth.md",
            file_hash="abc123def456",
            section_id="sec-0001",
            language="mermaid",
            source=src,
            start_line=10,
            end_line=18,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "flowchart")
        self.assertIn("ログイン要求", diag.elements)
        self.assertIn("認証処理", diag.elements)
        self.assertIn("トークン発行", diag.elements)
        self.assertIn("終了", diag.elements)
        self.assertEqual(len(diag.relations), 5)
        self.assertEqual(diag.relations[2]["label"], "Yes")

    def test_mermaid_sequence_with_activation(self) -> None:
        src = (
            "sequenceDiagram\n"
            "    participant U as User\n"
            "    participant S as Server\n"
            "    U->>+S: Login\n"
            "    S-->>-U: Token\n"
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
        self.assertEqual(len(diag.relations), 2)
        self.assertEqual(diag.relations[0]["text"], "Login")
        self.assertEqual(diag.relations[1]["text"], "Token")

    def test_plantuml_include_not_expanded_and_puml_alias(self) -> None:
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
            language="puml",
            source=src,
            start_line=1,
            end_line=5,
        )
        self.assertEqual(diag.language, "plantuml")
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "sequence")
        self.assertTrue(any("!include" in w for w in diag.warnings))

    def test_plantuml_state_diagram_marked_unsupported(self) -> None:
        src = (
            "@startuml\n"
            "[*] --> Idle\n"
            "Idle --> Running : start\n"
            "@enduml\n"
        )
        diag = parse_diagram(
            file_path="doc/design/state.md",
            file_hash="abc123def456",
            section_id="sec-0006",
            language="plantuml",
            source=src,
            start_line=1,
            end_line=5,
        )
        self.assertEqual(diag.parse_status, "unsupported")
        self.assertEqual(diag.diagram_type, "unknown")

    def test_plantuml_class_diagram_with_stereotype(self) -> None:
        src = (
            "@startuml\n"
            "class User <<Entity>> {\n"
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

    def test_mermaid_quoted_arrow_label_and_stadium_node(self) -> None:
        src = (
            "flowchart TD\n"
            '    A["Step 1 --> Step 2"] --> B(["Done"])\n'
            "    B --> C([Finish])\n"
        )
        diag = parse_diagram(
            file_path="doc/flow.md",
            file_hash="abc123def456",
            section_id="sec-0007",
            language="mermaid",
            source=src,
            start_line=1,
            end_line=4,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.elements, ("Step 1 --> Step 2", "Done", "Finish"))
        self.assertEqual(
            diag.relations,
            (
                {"from": "Step 1 --> Step 2", "to": "Done"},
                {"from": "Done", "to": "Finish"},
            ),
        )

    def test_plantuml_class_single_arrow_and_multiplicity(self) -> None:
        src = (
            "@startuml\n"
            "class User\n"
            "class Session\n"
            'User "1" -> "*" Session : owns\n'
            "Admin -|> User\n"
            "@enduml\n"
        )
        diag = parse_diagram(
            file_path="doc/cls.md",
            file_hash="abc123def456",
            section_id="sec-0008",
            language="plantuml",
            source=src,
            start_line=1,
            end_line=6,
        )
        self.assertEqual(diag.parse_status, "parsed")
        self.assertEqual(diag.diagram_type, "class")
        self.assertEqual(len(diag.relations), 2)
        self.assertEqual(diag.relations[0]["from"], "User")
        self.assertEqual(diag.relations[0]["to"], "Session")
        self.assertEqual(diag.relations[0]["label"], "owns")
        self.assertEqual(diag.relations[1]["from"], "Admin")
        self.assertEqual(diag.relations[1]["to"], "User")


if __name__ == "__main__":
    unittest.main()
