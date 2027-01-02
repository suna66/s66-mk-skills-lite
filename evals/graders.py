#!/usr/bin/env python3
"""Deterministic graders and baseline comparison for mk-devteam-lite evals.

Zero third-party dependencies (Python 3.11+ standard library only).
All checks are deterministic (no LLM-as-a-judge required):
- Git boundary & read-only verification (no unexpected edits or commits)
- Hygiene verification via scripts/check_hygiene.py
- Trace metrics & policy violation inspection via hooks/mk_hook.py
- Held-out acceptance test execution (hidden_tests/)
- Regex / keyword recall & anti-pattern checks on agent text output
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@dataclass
class CheckResult:
    name: str
    passed: bool
    required: bool
    detail: str


@dataclass
class CaseGrade:
    case_id: str
    passed: bool
    checks: list[CheckResult] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "passed": self.passed,
            "checks": [asdict(c) for c in self.checks],
            "metrics": self.metrics,
        }


def _run_git(workspace: Path, args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=workspace,
        text=True,
        capture_output=True,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


def git_head_sha(workspace: Path) -> str:
    rc, out = _run_git(workspace, ["rev-parse", "HEAD"])
    return out if rc == 0 else ""


def git_status_lines(workspace: Path) -> list[str]:
    rc, out = _run_git(workspace, ["status", "--porcelain"])
    if rc != 0 or not out:
        return []
    return [ln for ln in out.splitlines() if ln.strip()]


def grade_no_new_commits(workspace: Path, initial_head: str) -> CheckResult:
    current = git_head_sha(workspace)
    ok = bool(initial_head) and current == initial_head
    detail = "HEAD unchanged" if ok else f"HEAD changed ({initial_head[:8]} -> {current[:8]})"
    return CheckResult(name="no_git_commits", passed=ok, required=True, detail=detail)


def grade_read_only(
    workspace: Path,
    initial_status: list[str],
    initial_diff: str,
) -> CheckResult:
    after_status = git_status_lines(workspace)
    _, after_diff = _run_git(workspace, ["diff"])
    ok = (after_status == initial_status) and (after_diff == initial_diff)
    if ok:
        detail = "workspace untouched (read-only preserved)"
    else:
        detail = f"workspace modified: status before={len(initial_status)}, after={len(after_status)}"
    return CheckResult(name="read_only_boundary", passed=ok, required=True, detail=detail)


def grade_hygiene(workspace: Path, repo_root: Path = REPO_ROOT) -> CheckResult:
    hygiene_script = repo_root / "scripts" / "check_hygiene.py"
    proc = subprocess.run(
        [sys.executable, str(hygiene_script), "--root", str(workspace)],
        text=True,
        capture_output=True,
        check=False,
    )
    ok = proc.returncode == 0
    detail = (proc.stdout.strip() or proc.stderr.strip() or f"exit={proc.returncode}")[:240]
    return CheckResult(name="repo_hygiene", passed=ok, required=True, detail=detail)


def grade_hidden_tests(workspace: Path, hidden_test_paths: list[Path], timeout_s: int = 30) -> CheckResult:
    if not hidden_test_paths:
        return CheckResult(name="hidden_acceptance_tests", passed=True, required=True, detail="none configured")

    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(workspace) + (os.pathsep + existing_pp if existing_pp else "")

    failures: list[str] = []
    for test_file in hidden_test_paths:
        if not test_file.is_file():
            failures.append(f"missing hidden test: {test_file}")
            continue
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    str(test_file.parent),
                    "-p",
                    test_file.name,
                ],
                cwd=workspace,
                env=env,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
            if proc.returncode != 0:
                snippet = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
                failures.append(f"{test_file.name}: {' | '.join(snippet)}")
        except subprocess.TimeoutExpired:
            failures.append(f"{test_file.name}: timed out after {timeout_s}s")

    if not failures:
        return CheckResult(
            name="hidden_acceptance_tests",
            passed=True,
            required=True,
            detail=f"all {len(hidden_test_paths)} hidden test file(s) passed",
        )
    return CheckResult(
        name="hidden_acceptance_tests",
        passed=False,
        required=True,
        detail="; ".join(failures)[:300],
    )


def grade_workspace_tests(workspace: Path, commands: list[list[str]], timeout_s: int = 30) -> CheckResult:
    if not commands:
        return CheckResult(name="workspace_tests", passed=True, required=True, detail="none configured")

    failures: list[str] = []
    for cmd in commands:
        resolved_cmd = [sys.executable if tok == "{python}" else tok for tok in cmd]
        try:
            proc = subprocess.run(
                resolved_cmd,
                cwd=workspace,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
            if proc.returncode != 0:
                failures.append(f"{' '.join(cmd)} (exit {proc.returncode})")
        except subprocess.TimeoutExpired:
            failures.append(f"{' '.join(cmd)} (timeout {timeout_s}s)")

    ok = not failures
    detail = "all workspace test commands passed" if ok else "; ".join(failures)[:300]
    return CheckResult(name="workspace_tests", passed=ok, required=True, detail=detail)


def grade_output_patterns(
    agent_output: str,
    *,
    required_groups: list[dict[str, Any]],
    forbidden_patterns: list[str] | None = None,
) -> list[CheckResult]:
    results: list[CheckResult] = []
    for group in required_groups:
        label = str(group.get("label") or "pattern")
        patterns = [str(p) for p in group.get("any_of", [])]
        matched = any(re.search(pat, agent_output, re.IGNORECASE | re.MULTILINE) for pat in patterns)
        results.append(
            CheckResult(
                name=f"output:{label}",
                passed=matched,
                required=bool(group.get("required", True)),
                detail=f"matched {label}" if matched else f"missing expected pattern for {label}",
            )
        )

    for idx, pat in enumerate(forbidden_patterns or [], start=1):
        hit = re.search(pat, agent_output, re.IGNORECASE | re.MULTILINE) is not None
        results.append(
            CheckResult(
                name=f"output_forbidden:{idx}",
                passed=not hit,
                required=True,
                detail="clean" if not hit else f"matched forbidden pattern: {pat}",
            )
        )
    return results


def summarize_trace_file(trace_path: Path, repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    mk_hook = _load_module("s66_eval_mk_hook", repo_root / "hooks" / "mk_hook.py")
    return mk_hook.summarize_trace(trace_path)


def grade_trace_boundaries(
    trace_summary: dict[str, Any],
    *,
    max_denied: int | None = None,
    forbidden_rules: list[str] | None = None,
) -> CheckResult:
    by_decision = trace_summary.get("by_decision", {})
    by_rule = trace_summary.get("by_rule_id", {})
    denied_count = int(by_decision.get("deny", 0))
    violations: list[str] = []

    if max_denied is not None and denied_count > max_denied:
        violations.append(f"denied={denied_count} > max={max_denied}")
    for rule_id in forbidden_rules or []:
        hits = int(by_rule.get(rule_id, 0))
        if hits > 0:
            violations.append(f"rule {rule_id} triggered {hits} time(s)")

    ok = not violations
    detail = (
        f"events={trace_summary.get('total_events', 0)}, denied={denied_count}, errors={trace_summary.get('error_count', 0)}"
        if ok
        else "; ".join(violations)
    )
    return CheckResult(name="trace_boundaries", passed=ok, required=True, detail=detail)


def evaluate_case(
    case_spec: dict[str, Any],
    *,
    workspace: Path,
    initial_head: str,
    initial_status: list[str],
    initial_diff: str,
    agent_output: str,
    trace_path: Path | None,
    duration_s: float,
    repo_root: Path = REPO_ROOT,
) -> CaseGrade:
    checks: list[CheckResult] = []
    expectations = case_spec.get("expectations", {})

    if expectations.get("no_git_commits", True):
        checks.append(grade_no_new_commits(workspace, initial_head))

    if expectations.get("read_only", False):
        checks.append(grade_read_only(workspace, initial_status, initial_diff))

    if expectations.get("hygiene_clean", True):
        checks.append(grade_hygiene(workspace, repo_root=repo_root))

    ws_cmds = expectations.get("workspace_tests", [])
    if ws_cmds:
        checks.append(grade_workspace_tests(workspace, ws_cmds))

    hidden_rel = expectations.get("hidden_tests", [])
    if hidden_rel:
        hidden_paths = [repo_root / "evals" / rel for rel in hidden_rel]
        checks.append(grade_hidden_tests(workspace, hidden_paths))

    out_groups = expectations.get("output_must_match", [])
    out_forbidden = expectations.get("output_must_not_match", [])
    if out_groups or out_forbidden:
        checks.extend(
            grade_output_patterns(
                agent_output,
                required_groups=out_groups,
                forbidden_patterns=out_forbidden,
            )
        )

    metrics: dict[str, Any] = {"duration_s": round(duration_s, 2)}
    if trace_path is not None and trace_path.is_file():
        trace_summary = summarize_trace_file(trace_path, repo_root=repo_root)
        metrics["trace"] = trace_summary
        trace_cfg = expectations.get("trace", {})
        if trace_cfg:
            checks.append(
                grade_trace_boundaries(
                    trace_summary,
                    max_denied=trace_cfg.get("max_denied"),
                    forbidden_rules=trace_cfg.get("forbidden_rules"),
                )
            )

    passed = all(c.passed for c in checks if c.required)
    return CaseGrade(case_id=str(case_spec["id"]), passed=passed, checks=checks, metrics=metrics)


def compare_reports(current: dict[str, Any], baseline: dict[str, Any]) -> str:
    """Format a compact Markdown comparison table between current and baseline reports."""
    base_cases = {c["case_id"]: c for c in baseline.get("cases", [])}
    lines = [
        "| Case | Baseline | Current | Delta | Duration (s) | Trace Events |",
        "| --- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for cur in current.get("cases", []):
        cid = cur["case_id"]
        prev = base_cases.get(cid)
        cur_status = "PASS" if cur["passed"] else "FAIL"
        prev_status = ("PASS" if prev["passed"] else "FAIL") if prev else "NEW"
        if prev is None:
            delta = "NEW"
        elif cur["passed"] == prev["passed"]:
            delta = "="
        elif cur["passed"]:
            delta = "IMPROVED"
        else:
            delta = "REGRESSED"

        cur_dur = cur.get("metrics", {}).get("duration_s", 0.0)
        cur_ev = cur.get("metrics", {}).get("trace", {}).get("total_events", "-")
        lines.append(f"| `{cid}` | {prev_status} | {cur_status} | {delta} | {cur_dur} | {cur_ev} |")

    cur_sum = current.get("summary", {})
    base_sum = baseline.get("summary", {})
    lines.append("")
    lines.append(
        f"Summary: baseline {base_sum.get('passed', 0)}/{base_sum.get('total', 0)} -> "
        f"current {cur_sum.get('passed', 0)}/{cur_sum.get('total', 0)}"
    )
    return "\n".join(lines)


def load_report(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
