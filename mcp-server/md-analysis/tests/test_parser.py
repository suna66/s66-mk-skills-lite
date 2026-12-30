"""Tests for Markdown heading/section/fence/link/requirement-ID parsing."""

from __future__ import annotations

from pathlib import Path
import unittest

from markdown_analysis_mcp.config import AppConfig, DEFAULT_REQUIREMENT_PATTERNS, load_config
from markdown_analysis_mcp.parser import parse_document


class ParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = AppConfig()

    def test_ignores_headings_inside_fences(self) -> None:
        md = (
            "# Title\n"
            "intro\n"
            "```bash\n"
            "# not a heading\n"
            "echo hi\n"
            "```\n"
            "## Real Sub\n"
            "body\n"
        )
        doc = parse_document(
            file_path="doc/spec/a.md",
            raw_text=md,
            mtime_ns=1_700_000_000_000_000_000,
            file_size=len(md),
            config=self.config,
        )
        self.assertEqual([s.heading for s in doc.sections], ["Title", "Real Sub"])
        self.assertEqual(doc.sections[0].start_line, 1)
        self.assertEqual(doc.sections[0].end_line, 8)
        self.assertEqual(doc.sections[1].start_line, 7)
        self.assertEqual(doc.sections[1].end_line, 8)
        # Parent search_text excludes child section body to avoid duplicate hits.
        self.assertNotIn("body", doc.sections[0].search_text)
        self.assertIn("body", doc.sections[1].search_text)
        self.assertEqual(doc.fence_ranges, ((3, 6),))

    def test_preserves_preamble_before_first_heading(self) -> None:
        md = "---\ntitle: Auth\n---\nREQ-PRE-001 preamble note\n# Main\nbody\n"
        doc = parse_document(
            file_path="doc/spec/pre.md",
            raw_text=md,
            mtime_ns=1,
            file_size=len(md),
            config=self.config,
        )
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(doc.sections[0].level, 0)
        self.assertEqual(doc.sections[0].start_line, 1)
        self.assertEqual(doc.sections[0].end_line, 4)
        self.assertIn("REQ-PRE-001", doc.sections[0].requirement_ids)
        self.assertEqual(doc.sections[1].heading, "Main")

    def test_duplicate_headings_have_distinct_ids(self) -> None:
        md = "## Notes\nfirst\n\n## Notes\nsecond\n"
        doc = parse_document(
            file_path="doc/spec/dup.md",
            raw_text=md,
            mtime_ns=1_700_000_000_000_000_000,
            file_size=len(md),
            config=self.config,
        )
        self.assertEqual(len(doc.sections), 2)
        self.assertNotEqual(doc.sections[0].section_id, doc.sections[1].section_id)

    def test_document_without_headings_becomes_single_section(self) -> None:
        md = "plain text line 1\nplain text line 2\n"
        doc = parse_document(
            file_path="doc/notes.md",
            raw_text=md,
            mtime_ns=1_700_000_000_000_000_000,
            file_size=len(md),
            config=self.config,
        )
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual(doc.sections[0].level, 0)
        self.assertEqual(doc.sections[0].start_line, 1)
        self.assertEqual(doc.sections[0].end_line, 2)

    def test_section_id_changes_when_document_changes(self) -> None:
        md1 = "# Auth\nREQ-AUTH-001\n"
        md2 = "# Auth\nREQ-AUTH-001 updated\n"
        d1 = parse_document(
            file_path="doc/auth.md", raw_text=md1, mtime_ns=1, file_size=len(md1), config=self.config
        )
        d2 = parse_document(
            file_path="doc/auth.md", raw_text=md2, mtime_ns=2, file_size=len(md2), config=self.config
        )
        self.assertNotEqual(d1.sections[0].section_id, d2.sections[0].section_id)
        self.assertEqual(d1.sections[0].requirement_ids, ("REQ-AUTH-001",))

    def test_extracts_mk_devteam_lite_ids_and_rejects_partial_substrings(self) -> None:
        md = (
            "# Feature Spec\n"
            "- AC-01: Must enforce MFA.\n"
            "- QA-02 and `REV-03`, (Q-04 / CON-05)\n"
            "- Audit refs: AUD-06, SEC-07, OPT-008, ASM-09, WBS-1.2.\n"
            "- 日本語文中の要件AC-10およびQA-11を満たすこと。\n"
            "- Legacy IDs: REQ-AUTH-001, FR-02, NFR-03.\n"
            "- Should NOT false-match: RBAC-99, MAC-88, REQ-Q-77, ICON-66, SEC-2026-55, sec-01234567.\n"
        )
        doc = parse_document(
            file_path="docs/design/auth.md",
            raw_text=md,
            mtime_ns=1,
            file_size=len(md),
            config=self.config,
        )
        ids = doc.sections[0].requirement_ids
        expected = {
            "AC-01",
            "QA-02",
            "REV-03",
            "Q-04",
            "CON-05",
            "AUD-06",
            "SEC-07",
            "OPT-008",
            "ASM-09",
            "WBS-1.2",
            "AC-10",
            "QA-11",
            "REQ-AUTH-001",
            "REQ-Q-77",
            "FR-02",
            "NFR-03",
        }
        self.assertEqual(set(ids), expected)
        # Ensure NFR-03 did not also extract phantom FR-03, and REQ-Q-77 did not extract Q-77.
        self.assertNotIn("FR-03", ids)
        self.assertNotIn("Q-77", ids)
        self.assertNotIn("AC-99", ids)
        self.assertNotIn("AC-88", ids)
        self.assertNotIn("CON-66", ids)
        self.assertNotIn("SEC-2026", ids)

        ref_targets = {r.target for r in doc.references if r.ref_type == "requirement_id"}
        self.assertEqual(ref_targets, expected)

    def test_config_yaml_patterns_match_default_requirement_patterns(self) -> None:
        cfg_yaml = Path(__file__).resolve().parents[1] / "config.yaml"
        try:
            loaded = load_config(config_path=cfg_yaml)
            self.assertEqual(loaded.analysis.requirement_patterns, DEFAULT_REQUIREMENT_PATTERNS)
        except RuntimeError:
            pass
        lines = cfg_yaml.read_text(encoding="utf-8").splitlines()
        in_patterns = False
        yaml_patterns: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped == "requirement_patterns:":
                in_patterns = True
                continue
            if in_patterns:
                if stripped.startswith("- "):
                    yaml_patterns.append(stripped[2:].strip().strip("\"'"))
                elif stripped and not stripped.startswith("#"):
                    break
        self.assertEqual(tuple(yaml_patterns), DEFAULT_REQUIREMENT_PATTERNS)


if __name__ == "__main__":
    unittest.main()
