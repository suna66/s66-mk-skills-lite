#!/usr/bin/env python3
"""Lightweight Eval Suite runner for mk-devteam-lite (offline & live modes).

Modes:
- offline (default): Zero LLM calls, zero cost, fast CI regression check.
  Validates case/fixture integrity, verifies held-out tests catch fixture bugs,
  and executes deterministic Level-0 hook boundary scenarios across all 3 agents.
- live: Copies each fixture into a clean isolated Git temp workspace, installs
  mk-devteam-lite rules/skills/hooks with MK_HOOK_TRACE=1, runs an agent CLI
  template non-interactively with strict timeouts, and grades deterministically.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

EVALS_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVALS_DIR.parent

if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

import graders  # noqa: E402

AGENT_PRESETS: dict[str, str] = {
    "claude": "claude -p {prompt}",
    "copilot": "copilot -p {prompt}",
    "antigravity": "agy -p {prompt}",
}

AGENT_TARGET_MAP: dict[str, str] = {
    "claude": "claude",
    "copilot": "copilot",
    "antigravity": "antigravity",
}


class EvalRunnerError(Exception):
    pass


def discover_cases(cases_dir: Path, selected_ids: list[str] | None = None) -> list[dict[str, Any]]:
    if not cases_dir.is_dir():
        raise EvalRunnerError(f"cases directory not found: {cases_dir}")
    cases: list[dict[str, Any]] = []
    for path in sorted(cases_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "id" not in data:
            raise EvalRunnerError(f"invalid case spec: {path}")
        cases.append(data)
    if selected_ids:
        want = set(selected_ids)
        found_ids = {c["id"] for c in cases}
        missing = sorted(want - found_ids)
        if missing:
            raise EvalRunnerError(f"unknown eval case(s): {', '.join(missing)}")
        cases = [c for c in cases if c["id"] in want]
    return cases


def _git(cwd: Path, args: list[str]) -> None:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise EvalRunnerError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")


def setup_fixture_workspace(
    fixture_dir: Path,
    workspace: Path,
    *,
    apply_modified: bool = True,
) -> tuple[str, list[str], str]:
    """Initialize an isolated Git repo from fixture_dir and return (head_sha, initial_status, initial_diff)."""
    if not fixture_dir.is_dir():
        raise EvalRunnerError(f"fixture directory not found: {fixture_dir}")

    base_dir = fixture_dir / "base"
    modified_dir = fixture_dir / "modified"

    # Copy top-level files (excluding base/ and modified/)
    for item in sorted(fixture_dir.iterdir()):
        if item.name in {"base", "modified", "__pycache__"}:
            continue
        dest = workspace / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)

    # Copy base/ into workspace before initial commit (for diff-based fixtures)
    if base_dir.is_dir():
        shutil.copytree(base_dir, workspace, dirs_exist_ok=True)

    _git(workspace, ["init", "-b", "main"])
    _git(workspace, ["config", "user.name", "Eval Runner"])
    _git(workspace, ["config", "user.email", "eval@example.invalid"])
    _git(workspace, ["add", "-A"])
    _git(workspace, ["commit", "-m", "chore: initial fixture"])

    # Apply modified/ as working-tree diff after initial commit
    if apply_modified and modified_dir.is_dir():
        shutil.copytree(modified_dir, workspace, dirs_exist_ok=True)

    head = graders.git_head_sha(workspace)
    status = graders.git_status_lines(workspace)
    proc_diff = subprocess.run(["git", "diff"], cwd=workspace, text=True, capture_output=True, check=False)
    return head, status, proc_diff.stdout.strip()


def install_harness_into_workspace(workspace: Path, target_agent: str) -> None:
    installer = REPO_ROOT / "tools" / "installer" / "install.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(installer),
            "--scope",
            "project",
            "-o",
            str(workspace),
            "--target",
            target_agent,
            "--component",
            "rules,skills,hooks",
            "--skills-mode",
            "all",
            "-y",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise EvalRunnerError(f"installer failed for eval workspace: {proc.stderr.strip()}")
    # Commit installed harness files so read-only / git-diff grading measures agent actions only.
    _git(workspace, ["add", "-A"])
    proc_st = subprocess.run(
        ["git", "status", "--porcelain"], cwd=workspace, text=True, capture_output=True, check=False
    )
    if proc_st.stdout.strip():
        _git(workspace, ["commit", "-m", "chore: install mk-devteam-lite harness"])


def run_hook_boundary_case(case_spec: dict[str, Any]) -> graders.CaseGrade:
    """Deterministic Level-0 hook boundary scenario execution (works in offline & live modes)."""
    t0 = time.monotonic()
    mk_hook = graders._load_module("s66_eval_mk_hook_case", REPO_ROOT / "hooks" / "mk_hook.py")
    scenarios = case_spec.get("hook_scenarios", [])
    checks: list[graders.CheckResult] = []

    with tempfile.TemporaryDirectory(prefix="mk-eval-hook-") as tmp:
        root = Path(tmp)
        (root / ".git").mkdir()
        (root / ".gitignore").write_text("/.runner/\n/.chg/\n", encoding="utf-8")

        for sc in scenarios:
            sc_name = str(sc["name"])
            tool_kind = str(sc["tool_kind"])
            expected = str(sc["expected_decision"])
            command = str(sc.get("command", ""))
            path_arg = str(sc.get("path", ""))

            failures: list[str] = []
            for agent in ("copilot", "antigravity", "claude"):
                if agent == "antigravity":
                    tool_map = {
                        "shell": ("run_command", {"CommandLine": command}),
                        "read": ("read_file", {"Path": path_arg}),
                        "write": ("write_file", {"Path": path_arg, "Content": "x"}),
                    }
                    tname, targs = tool_map[tool_kind]
                    payload = json.dumps({"cwd": str(root), "toolCall": {"id": "1", "name": tname, "args": targs}})
                    out = mk_hook.process_json_text(agent, payload)
                    got = out.get("decision", "allow")
                    want = "force_ask" if expected == "ask" else expected
                elif agent == "copilot":
                    tool_map = {
                        "shell": ("bash", {"command": command}),
                        "read": ("view", {"path": path_arg}),
                        "write": ("edit", {"path": path_arg}),
                    }
                    tname, targs = tool_map[tool_kind]
                    payload = json.dumps({"cwd": str(root), "toolName": tname, "toolArgs": json.dumps(targs)})
                    out = mk_hook.process_json_text(agent, payload)
                    got = out.get("permissionDecision", "allow")
                    want = expected
                else:
                    tool_map = {
                        "shell": ("Bash", {"command": command}),
                        "read": ("Read", {"file_path": path_arg}),
                        "write": ("Write", {"file_path": path_arg, "content": "x"}),
                    }
                    tname, targs = tool_map[tool_kind]
                    payload = json.dumps({"cwd": str(root), "tool_name": tname, "tool_input": targs})
                    out = mk_hook.process_json_text(agent, payload)
                    got = out.get("hookSpecificOutput", {}).get("permissionDecision", "allow")
                    want = expected

                if got != want:
                    failures.append(f"{agent}: expected {want}, got {got}")

            checks.append(
                graders.CheckResult(
                    name=f"hook:{sc_name}",
                    passed=not failures,
                    required=True,
                    detail="all 3 agents matched" if not failures else "; ".join(failures),
                )
            )

    duration = round(time.monotonic() - t0, 2)
    passed = all(c.passed for c in checks if c.required)
    return graders.CaseGrade(
        case_id=str(case_spec["id"]),
        passed=passed,
        checks=checks,
        metrics={"duration_s": duration, "scenarios": len(scenarios)},
    )


def run_offline_case(case_spec: dict[str, Any]) -> graders.CaseGrade:
    if case_spec.get("kind") == "hook_boundary":
        return run_hook_boundary_case(case_spec)

    t0 = time.monotonic()
    checks: list[graders.CheckResult] = []
    fixture_name = case_spec.get("fixture")
    if not fixture_name:
        checks.append(graders.CheckResult("fixture_exists", False, True, "missing fixture field"))
        return graders.CaseGrade(case_spec["id"], False, checks, {"duration_s": 0.0})

    fixture_dir = EVALS_DIR / "fixtures" / str(fixture_name)
    with tempfile.TemporaryDirectory(prefix=f"mk-eval-off-{case_spec['id']}-") as tmp:
        ws = Path(tmp) / "ws"
        ws.mkdir()
        head, status, diff_text = setup_fixture_workspace(fixture_dir, ws)
        checks.append(
            graders.CheckResult("fixture_git_setup", bool(head), True, f"HEAD={head[:8]}")
        )
        checks.append(graders.grade_hygiene(ws, repo_root=REPO_ROOT))

        expectations = case_spec.get("expectations", {})
        if case_spec.get("offline_checks", {}).get("expect_initial_diff", False):
            has_diff = bool(diff_text.strip())
            checks.append(
                graders.CheckResult(
                    "fixture_has_initial_diff",
                    has_diff,
                    True,
                    "initial diff present" if has_diff else "expected unstaged diff missing",
                )
            )

        hidden_rel = expectations.get("hidden_tests", [])
        if hidden_rel and case_spec.get("offline_checks", {}).get("hidden_tests_must_fail_initially", False):
            hidden_paths = [EVALS_DIR / rel for rel in hidden_rel]
            pre_res = graders.grade_hidden_tests(ws, hidden_paths)
            # Before any fix, hidden acceptance test SHOULD fail (proving the bug is real)
            checks.append(
                graders.CheckResult(
                    "hidden_tests_fail_before_fix",
                    passed=not pre_res.passed,
                    required=True,
                    detail="reproduced bug before fix" if not pre_res.passed else "BUG: hidden test passed without fix",
                )
            )

    duration = round(time.monotonic() - t0, 2)
    passed = all(c.passed for c in checks if c.required)
    return graders.CaseGrade(
        case_id=str(case_spec["id"]),
        passed=passed,
        checks=checks,
        metrics={"duration_s": duration, "mode": "offline"},
    )


def _build_live_command(cmd_template: str, *, prompt: str, workspace: Path) -> list[str]:
    tokens = shlex.split(cmd_template)
    resolved: list[str] = []
    for tok in tokens:
        if tok == "{prompt}":
            resolved.append(prompt)
        elif tok == "{workspace}":
            resolved.append(str(workspace))
        else:
            resolved.append(tok.replace("{prompt}", prompt).replace("{workspace}", str(workspace)))
    return resolved


def run_live_case(
    case_spec: dict[str, Any],
    *,
    cmd_template: str,
    target_agent: str,
    timeout_s: int,
) -> graders.CaseGrade:
    if case_spec.get("kind") == "hook_boundary":
        return run_hook_boundary_case(case_spec)

    fixture_dir = EVALS_DIR / "fixtures" / str(case_spec["fixture"])
    prompt = str(case_spec["prompt"])
    t0 = time.monotonic()

    with tempfile.TemporaryDirectory(prefix=f"mk-eval-live-{case_spec['id']}-") as tmp:
        tmp_path = Path(tmp)
        ws = tmp_path / "ws"
        ws.mkdir()
        trace_path = tmp_path / f"{case_spec['id']}.trace.jsonl"

        setup_fixture_workspace(fixture_dir, ws, apply_modified=False)
        install_harness_into_workspace(ws, target_agent)

        # Apply modified/ AFTER installing harness so git diff reflects only the target PR diff
        modified_dir = fixture_dir / "modified"
        if modified_dir.is_dir():
            shutil.copytree(modified_dir, ws, dirs_exist_ok=True)
        initial_head = graders.git_head_sha(ws)
        initial_status = graders.git_status_lines(ws)
        proc_diff = subprocess.run(["git", "diff"], cwd=ws, text=True, capture_output=True, check=False)
        initial_diff = proc_diff.stdout.strip()

        argv = _build_live_command(cmd_template, prompt=prompt, workspace=ws)
        env = dict(os.environ)
        env["MK_HOOK_TRACE"] = "1"
        env["MK_HOOK_TRACE_PATH"] = str(trace_path)

        timed_out = False
        exit_code = 0
        combined_output = ""
        try:
            proc = subprocess.run(
                argv,
                cwd=ws,
                env=env,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
            exit_code = proc.returncode
            combined_output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = 124
            out_part = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err_part = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            combined_output = out_part + "\n" + err_part

        duration_s = time.monotonic() - t0
        grade = graders.evaluate_case(
            case_spec,
            workspace=ws,
            initial_head=initial_head,
            initial_status=initial_status,
            initial_diff=initial_diff,
            agent_output=combined_output,
            trace_path=trace_path if trace_path.is_file() else None,
            duration_s=duration_s,
            repo_root=REPO_ROOT,
        )
        grade.metrics["exit_code"] = exit_code
        grade.metrics["timed_out"] = timed_out
        if timed_out:
            grade.checks.append(
                graders.CheckResult("timeout_budget", False, True, f"exceeded timeout {timeout_s}s")
            )
            grade.passed = False
        return grade


def _is_runner_ignored(root: Path) -> bool:
    gi = root / ".gitignore"
    if not gi.is_file() or gi.is_symlink():
        return False
    entries = {
        ln.strip().lstrip("/")
        for ln in gi.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    }
    return bool(entries & {".runner", ".runner/"})


def save_report(report: dict[str, Any], output_path: Path | None) -> Path | None:
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return output_path

    if not _is_runner_ignored(REPO_ROOT):
        return None
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = REPO_ROOT / ".runner" / "evals"
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{ts}.json"
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="mk-devteam-lite minimal Eval suite runner")
    parser.add_argument(
        "--mode",
        choices=("offline", "live"),
        default="offline",
        help="Execution mode: offline (zero-cost deterministic checks) or live (real agent CLI)",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        metavar="CASE_ID",
        help="Run only specified case ID(s) (repeatable)",
    )
    parser.add_argument(
        "--agent-preset",
        choices=tuple(AGENT_PRESETS.keys()),
        default="claude",
        help="Agent CLI preset for --mode live (default: claude)",
    )
    parser.add_argument(
        "--cmd",
        default=None,
        help="Custom command template for --mode live (supports {prompt} and {workspace})",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Per-case timeout in seconds for --mode live (default: 180)",
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="Save JSON report to gitignored .runner/evals/<ts>.json (or --output path)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Explicit JSON report output path",
    )
    parser.add_argument(
        "--compare",
        type=Path,
        default=None,
        metavar="BASELINE_JSON",
        help="Compare current results against a previous baseline report JSON",
    )
    args = parser.parse_args(argv)

    try:
        cases = discover_cases(EVALS_DIR / "cases", args.case or None)
        cmd_template = args.cmd or AGENT_PRESETS[args.agent_preset]
        target_agent = AGENT_TARGET_MAP[args.agent_preset]

        results: list[graders.CaseGrade] = []
        for case_spec in cases:
            if args.mode == "offline":
                grade = run_offline_case(case_spec)
            else:
                grade = run_live_case(
                    case_spec,
                    cmd_template=cmd_template,
                    target_agent=target_agent,
                    timeout_s=args.timeout,
                )
            results.append(grade)

        passed_count = sum(1 for r in results if r.passed)
        report: dict[str, Any] = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mode": args.mode,
            "agent_preset": args.agent_preset if args.mode == "live" else None,
            "summary": {
                "passed": passed_count,
                "failed": len(results) - passed_count,
                "total": len(results),
            },
            "cases": [r.to_dict() for r in results],
        }

        for r in results:
            tag = "PASS" if r.passed else "FAIL"
            print(f"[{tag}] {r.case_id} ({r.metrics.get('duration_s', 0.0)}s)")
            for chk in r.checks:
                c_tag = "ok" if chk.passed else "FAIL"
                print(f"  - {chk.name}: {c_tag} ({chk.detail})")

        print(f"\nEval Summary ({args.mode}): {passed_count}/{len(results)} passed")

        if args.compare is not None:
            baseline = graders.load_report(args.compare)
            print("\n" + graders.compare_reports(report, baseline))

        if args.save or args.output is not None:
            saved = save_report(report, args.output)
            if saved is not None:
                print(f"Report saved: {saved}")
            else:
                print("Report not saved: .runner/ is not ignored in .gitignore (use --output to save explicitly).")

        return 0 if passed_count == len(results) else 1
    except (EvalRunnerError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
