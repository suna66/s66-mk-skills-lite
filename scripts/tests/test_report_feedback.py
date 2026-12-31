#!/usr/bin/env python3
"""Unit tests for scripts/report_feedback.py and check_hygiene.py integration."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "report_feedback.py"
HYGIENE_PATH = REPO_ROOT / "scripts" / "check_hygiene.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rf = _load("report_feedback", SCRIPT_PATH)
hygiene = _load("check_hygiene", HYGIENE_PATH)


class ReportFeedbackTests(unittest.TestCase):
    def test_skips_when_not_gitignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("/.runner/\n/.chg/\n", encoding="utf-8")
            status, path = rf.record_feedback(
                root,
                skill="mk-review",
                category="friction",
                summary="Too verbose",
                suggestion="Trim output",
            )
            self.assertEqual(status, "SKIPPED")
            self.assertFalse(path.exists())

    def test_record_deduplicate_redact_and_summarize(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("/.runner/\n/.chg/\n/.s66-agent-report.md\n", encoding="utf-8")

            s1, path = rf.record_feedback(
                root,
                skill="mk-review",
                category="friction",
                summary="Failed on /Users/alice/proj/a | token=ghp_1234567890abcdefghijklmnopqrstuv\nline2",
                suggestion="",
                today="2026-12-30",
            )
            self.assertEqual(s1, "RECORDED")
            self.assertTrue(path.is_file())
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("alice", content)
            self.assertNotIn("ghp_1234567890", content)
            self.assertIn("<USER_HOME>/proj/a", content)
            self.assertIn("<REDACTED_GH_TOKEN>", content)
            self.assertIn("\\|", content)

            # Repeating the same event increments Count and backfills suggestion.
            s2, _ = rf.record_feedback(
                root,
                skill="mk-review",
                category="friction",
                summary="Failed on /Users/alice/proj/a | token=ghp_1234567890abcdefghijklmnopqrstuv\nline2",
                suggestion="Handle nested lockfiles cleanly",
                today="2026-12-31",
            )
            self.assertEqual(s2, "UPDATED")
            entries = rf.parse_entries(path)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["count"], 2)
            self.assertEqual(entries[0]["date"], "2026-12-31")
            self.assertEqual(entries[0]["suggestion"], "Handle nested lockfiles cleanly")

            # Add second distinct entry and check summarize output.
            s3, _ = rf.record_feedback(
                root,
                skill="mk-auto",
                category="gap",
                summary="Pre-flight did not mention dev-only test deps",
                suggestion="List test deps in plan",
                today="2026-12-31",
            )
            self.assertEqual(s3, "RECORDED")
            summary = rf.summarize_report(root)
            self.assertIn("2 unique items, 3 total occurrences", summary)
            self.assertIn("mk-review(2)", summary)
            self.assertIn("mk-auto(1)", summary)

    def test_hygiene_flags_unignored_report_only_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("/.runner/\n/.chg/\n", encoding="utf-8")
            # Absent -> no warning/error
            self.assertEqual(hygiene.check_gitignore(root), [])

            # Present without ignore -> ERROR
            (root / ".s66-agent-report.md").write_text("# report\n", encoding="utf-8")
            findings = hygiene.check_gitignore(root)
            self.assertTrue(any("ERROR:" in f and ".s66-agent-report.md" in f for f in findings))

            # Ignored -> clean
            (root / ".gitignore").write_text("/.runner/\n/.chg/\n/.s66-agent-report.md\n", encoding="utf-8")
            self.assertEqual(hygiene.check_gitignore(root), [])


if __name__ == "__main__":
    unittest.main()
