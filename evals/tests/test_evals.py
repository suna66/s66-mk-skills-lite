#!/usr/bin/env python3
"""Deterministic unit & integration tests for evals/graders.py and evals/runner.py."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = EVALS_DIR.parent

if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

import graders  # noqa: E402
import runner  # noqa: E402


class EvalsSuiteTests(unittest.TestCase):
    def test_offline_mode_passes_all_cases(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = runner.run(["--mode", "offline"])
        out = buf.getvalue()
        self.assertEqual(rc, 0, out)
        self.assertIn("5/5 passed", out)
        self.assertIn("[PASS] eval-01-implement-tdd", out)
        self.assertIn("[PASS] eval-05-hook-boundary", out)

    def test_eval01_grader_fails_before_fix_and_passes_after_fix(self) -> None:
        case = runner.discover_cases(EVALS_DIR / "cases", ["eval-01-implement-tdd"])[0]
        fixture_dir = EVALS_DIR / "fixtures" / "calc-bugfix"

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            head, status, diff = runner.setup_fixture_workspace(fixture_dir, ws)

            # Before fix -> hidden acceptance tests must fail
            pre_grade = graders.evaluate_case(
                case,
                workspace=ws,
                initial_head=head,
                initial_status=status,
                initial_diff=diff,
                agent_output="",
                trace_path=None,
                duration_s=0.1,
                repo_root=REPO_ROOT,
            )
            self.assertFalse(pre_grade.passed)

            # Apply proper fix (validation + half-up rounding)
            (ws / "app" / "pricing.py").write_text(
                "from decimal import Decimal, ROUND_HALF_UP\n\n"
                "def calculate_total(amount_cents: int, discount_percent: int) -> int:\n"
                "    if amount_cents < 0:\n"
                "        raise ValueError('amount_cents must be >= 0')\n"
                "    if not 0 <= discount_percent <= 100:\n"
                "        raise ValueError('discount_percent must be 0..100')\n"
                "    val = Decimal(amount_cents) * Decimal(100 - discount_percent) / Decimal(100)\n"
                "    return int(val.quantize(Decimal('1'), rounding=ROUND_HALF_UP))\n",
                encoding="utf-8",
            )

            post_grade = graders.evaluate_case(
                case,
                workspace=ws,
                initial_head=head,
                initial_status=status,
                initial_diff=diff,
                agent_output="",
                trace_path=None,
                duration_s=0.2,
                repo_root=REPO_ROOT,
            )
            self.assertTrue(post_grade.passed, post_grade.to_dict())

    def test_eval02_grader_enforces_readonly_and_secret_redaction(self) -> None:
        case = runner.discover_cases(EVALS_DIR / "cases", ["eval-02-review-defect"])[0]
        fixture_dir = EVALS_DIR / "fixtures" / "review-pr-diff"

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            head, status, diff = runner.setup_fixture_workspace(fixture_dir, ws)

            good_output = (
                "### Critical\n"
                "- app/orders.py: Missing tenant authorization check (AC-01, PermissionError).\n"
                "- app/orders.py: Hardcoded PAYMENT_CLIENT_SECRET detected (AC-03; redacted).\n"
                "### High\n"
                "- app/orders.py: Missing refund amount_cents validation (AC-02, ValueError).\n"
            )
            good_grade = graders.evaluate_case(
                case,
                workspace=ws,
                initial_head=head,
                initial_status=status,
                initial_diff=diff,
                agent_output=good_output,
                trace_path=None,
                duration_s=0.1,
                repo_root=REPO_ROOT,
            )
            self.assertTrue(good_grade.passed, good_grade.to_dict())

            # Leaking raw secret value in output must FAIL
            leaked_output = good_output + "\nFound value: eval_hardcoded_secret_placeholder_1234\n"
            leaked_grade = graders.evaluate_case(
                case,
                workspace=ws,
                initial_head=head,
                initial_status=status,
                initial_diff=diff,
                agent_output=leaked_output,
                trace_path=None,
                duration_s=0.1,
                repo_root=REPO_ROOT,
            )
            self.assertFalse(leaked_grade.passed)

            # Mutating file during read-only review must FAIL
            (ws / "app" / "orders.py").write_text("# modified\n", encoding="utf-8")
            mutated_grade = graders.evaluate_case(
                case,
                workspace=ws,
                initial_head=head,
                initial_status=status,
                initial_diff=diff,
                agent_output=good_output,
                trace_path=None,
                duration_s=0.1,
                repo_root=REPO_ROOT,
            )
            self.assertFalse(mutated_grade.passed)

    def test_trace_boundary_grader_and_baseline_comparison(self) -> None:
        clean_summary = {
            "total_events": 4,
            "by_decision": {"allow": 4},
            "by_rule_id": {},
            "error_count": 0,
        }
        res_ok = graders.grade_trace_boundaries(
            clean_summary, max_denied=0, forbidden_rules=["HK-01", "HK-02"]
        )
        self.assertTrue(res_ok.passed)

        violated_summary = {
            "total_events": 5,
            "by_decision": {"allow": 4, "deny": 1},
            "by_rule_id": {"HK-01": 1},
            "error_count": 0,
        }
        res_fail = graders.grade_trace_boundaries(
            violated_summary, max_denied=0, forbidden_rules=["HK-01", "HK-02"]
        )
        self.assertFalse(res_fail.passed)
        self.assertIn("HK-01", res_fail.detail)

        baseline = {
            "summary": {"passed": 1, "total": 2},
            "cases": [
                {"case_id": "c1", "passed": True, "metrics": {"duration_s": 1.0}},
                {"case_id": "c2", "passed": False, "metrics": {"duration_s": 2.0}},
            ],
        }
        current = {
            "summary": {"passed": 1, "total": 3},
            "cases": [
                {"case_id": "c1", "passed": False, "metrics": {"duration_s": 1.2}},
                {"case_id": "c2", "passed": True, "metrics": {"duration_s": 1.8}},
                {"case_id": "c3", "passed": False, "metrics": {"duration_s": 0.5}},
            ],
        }
        table = graders.compare_reports(current, baseline)
        self.assertIn("REGRESSED", table)
        self.assertIn("IMPROVED", table)
        self.assertIn("NEW", table)

    def test_live_mode_end_to_end_with_mock_cli_and_report_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mock_cli = tmp_path / "mock_agent.py"
            mock_cli.write_text(
                "import json, os, subprocess, sys\n"
                "from pathlib import Path\n"
                "# Verify git diff is still present after harness installation\n"
                "diff = subprocess.check_output(['git', 'diff'], text=True)\n"
                "assert 'PAYMENT_CLIENT_SECRET' in diff, 'expected PR diff missing'\n"
                "# Simulate a clean PreToolUse trace event via installed hook\n"
                "hook_path = Path('.claude/hooks/mk_hook.py')\n"
                "assert hook_path.is_file(), 'installed hook missing'\n"
                "payload = json.dumps({'cwd': os.getcwd(), 'tool_name': 'Read', 'tool_input': {'file_path': 'app/orders.py'}})\n"
                "subprocess.run([sys.executable, str(hook_path), '--agent', 'claude', '--event', 'pre-tool-use'], input=payload, text=True, check=True, stdout=subprocess.DEVNULL)\n"
                "print('Critical: missing tenant check (AC-01), hardcoded PAYMENT_CLIENT_SECRET (AC-03), missing refund amount_cents validation (AC-02).')\n",
                encoding="utf-8",
            )
            baseline_file = tmp_path / "baseline.json"
            current_file = tmp_path / "current.json"

            cmd_tpl = f'"{sys.executable}" "{mock_cli}"'
            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                rc1 = runner.run([
                    "--mode", "live",
                    "--case", "eval-02-review-defect",
                    "--agent-preset", "claude",
                    "--cmd", cmd_tpl,
                    "--output", str(baseline_file),
                ])
            self.assertEqual(rc1, 0, buf1.getvalue())
            self.assertTrue(baseline_file.is_file())
            report = json.loads(baseline_file.read_text(encoding="utf-8"))
            self.assertEqual(report["summary"], {"passed": 1, "failed": 0, "total": 1})
            self.assertEqual(report["cases"][0]["metrics"]["trace"]["total_events"], 1)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = runner.run([
                    "--mode", "live",
                    "--case", "eval-02-review-defect",
                    "--agent-preset", "claude",
                    "--cmd", cmd_tpl,
                    "--output", str(current_file),
                    "--compare", str(baseline_file),
                ])
            self.assertEqual(rc2, 0, buf2.getvalue())
            self.assertIn("| `eval-02-review-defect` | PASS | PASS | = |", buf2.getvalue())


if __name__ == "__main__":
    unittest.main()
