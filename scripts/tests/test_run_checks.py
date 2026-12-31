#!/usr/bin/env python3
"""Unit tests for scripts/run_checks.py."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "run_checks.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("run_checks", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_checks"] = mod
    spec.loader.exec_module(mod)
    return mod


run_checks = _load_module()


class RunChecksTests(unittest.TestCase):
    def test_pass_output_compacted_and_ansi_stripped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_snippet = (
                "for i in range(40): print(f'\\x1b[32mPASS test_{i}\\x1b[0m')\n"
                "print('40 passed in 0.42s')\n"
            )
            rc, report = run_checks.run_command(
                root,
                [sys.executable, "-c", py_snippet],
                timeout=15,
                pass_lines=5,
                max_lines=40,
                max_chars=4000,
                no_log=False,
            )
            self.assertEqual(rc, 0)
            self.assertIn("Check Result: PASS", report)
            self.assertIn("40 passed in 0.42s", report)
            self.assertNotIn("\x1b[", report)
            # Without .gitignore ignoring .runner/, no .runner/ directory is created.
            self.assertFalse((root / ".runner").exists())
            self.assertLess(len(report.splitlines()), 18)

    def test_fail_collapses_vendor_frames_redacts_secrets_and_saves_log_when_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("/.runner/\n", encoding="utf-8")
            py_snippet = (
                "import sys\n"
                "print('PASS test_ok')\n"
                "print('  File \"/app/.venv/lib/python3.11/site-packages/pkg/a.py\", line 1')\n"
                "print('  File \"/app/.venv/lib/python3.11/site-packages/pkg/b.py\", line 2')\n"
                "print('  File \"src/auth.py\", line 42')\n"
                "print('AssertionError: Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secretpayload')\n"
                "print('api_key=sk-1234567890abcdefghijklmnop')\n"
                "sys.exit(1)\n"
            )
            rc, report = run_checks.run_command(
                root,
                [sys.executable, "-c", py_snippet],
                timeout=15,
                pass_lines=5,
                max_lines=40,
                max_chars=4000,
                no_log=False,
            )
            self.assertEqual(rc, 1)
            self.assertIn("Check Result: FAIL", report)
            self.assertIn("vendor/runtime frame(s) omitted", report)
            self.assertIn("src/auth.py", report)
            self.assertIn("<REDACTED>", report)
            self.assertNotIn("secretpayload", report)
            self.assertNotIn("sk-1234567890", report)
            self.assertIn("full_log: .runner/checks/", report)
            logs = list((root / ".runner" / "checks").glob("*.log"))
            self.assertEqual(len(logs), 1)
            log_text = logs[0].read_text(encoding="utf-8")
            self.assertNotIn("secretpayload", log_text)

    def test_timeout_returns_124(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, report = run_checks.run_command(
                Path(tmp),
                [sys.executable, "-c", "import time; time.sleep(5)"],
                timeout=1,
                pass_lines=5,
                max_lines=20,
                max_chars=2000,
                no_log=True,
            )
            self.assertEqual(rc, 124)
            self.assertIn("Check Result: TIMEOUT", report)


if __name__ == "__main__":
    unittest.main()
