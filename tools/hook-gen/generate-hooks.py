#!/usr/bin/env python3
"""Generate and safely merge mk-devteam-lite PreToolUse guardrail hooks.

Supports GitHub Copilot, Google Antigravity, and Claude Code across both
project and global scopes using Python 3.11+ standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

SCOPES = ("project", "global")
TARGETS = ("copilot", "antigravity", "claude")

ANTIGRAVITY_HOOK_NAME = "mk-devteam-guard"
ANTIGRAVITY_TOOL_MATCHER = (
    "run_command|shell|execute_command|"
    "read_file|view_file|view_file_outline|view_code_item|grep_search|find_by_name|"
    "write_file|edit_file|write_to_file|replace_file_content|multi_replace_file_content|create_file"
)
CLAUDE_TOOL_MATCHER = "Bash|Read|Edit|Write|MultiEdit|NotebookEdit|Grep|Glob"
CLAUDE_MANAGED_MARKER = "mk_hook.py --agent claude"


class HookGenError(Exception):
    pass


def path_status(path: Path) -> os.stat_result | None:
    try:
        status = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(status.st_mode) or (
        getattr(status, "st_file_attributes", 0) & getattr(status, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    ):
        raise HookGenError(f"refusing linked path: {path}")
    return status


def _check_parent_dirs(base_root: Path, target_path: Path) -> None:
    try:
        rel = target_path.relative_to(base_root)
    except ValueError:
        rel = Path(target_path.name)
        base_root = target_path.parent
    for parent in reversed(rel.parents):
        if parent == Path("."):
            continue
        directory = base_root / parent
        status = path_status(directory)
        if status is not None and not stat.S_ISDIR(status.st_mode):
            raise HookGenError(f"expected a directory: {directory}")


def _load_existing_json_object(path: Path) -> tuple[bytes | None, dict[str, object]]:
    status = path_status(path)
    if status is None:
        return None, {}
    if not stat.S_ISREG(status.st_mode):
        raise HookGenError(f"expected a regular config file: {path}")
    raw = path.read_bytes()
    try:
        loaded = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HookGenError(f"existing config is not valid JSON: {path}") from exc
    if not isinstance(loaded, dict):
        raise HookGenError(f"existing config root must be a JSON object: {path}")
    return raw, loaded


def hook_destinations(
    scope: str, target: str, project_root: Path, home: Path
) -> tuple[Path, Path]:
    """Return (script_dest_path, config_dest_path) for a given scope and target."""
    if scope == "project":
        mapping = {
            "copilot": (
                project_root / ".github" / "hooks" / "scripts" / "mk_hook.py",
                project_root / ".github" / "hooks" / "mk-hooks.json",
            ),
            "antigravity": (
                project_root / ".agents" / "hooks" / "mk_hook.py",
                project_root / ".agents" / "hooks.json",
            ),
            "claude": (
                project_root / ".claude" / "hooks" / "mk_hook.py",
                project_root / ".claude" / "settings.json",
            ),
        }
    else:
        mapping = {
            "copilot": (
                home / ".copilot" / "hooks" / "scripts" / "mk_hook.py",
                home / ".copilot" / "hooks" / "mk-hooks.json",
            ),
            "antigravity": (
                home / ".gemini" / "config" / "hooks" / "mk_hook.py",
                home / ".gemini" / "config" / "hooks.json",
            ),
            "claude": (
                home / ".claude" / "hooks" / "mk_hook.py",
                home / ".claude" / "settings.json",
            ),
        }
    return mapping[target]


def _build_copilot_config(scope: str, script_dest: Path, project_root: Path) -> dict[str, object]:
    if scope == "project":
        rel_posix = script_dest.relative_to(project_root).as_posix()
        bash_base = f"python3 {rel_posix} --agent copilot"
        ps_base = f"python {rel_posix} --agent copilot"
    else:
        abs_posix = script_dest.resolve().as_posix()
        bash_base = f'python3 "{abs_posix}" --agent copilot'
        ps_base = f'python "{script_dest.resolve()}" --agent copilot'

    return {
        "version": 1,
        "hooks": {
            "preToolUse": [
                {
                    "type": "command",
                    "bash": f"{bash_base} --event pre-tool-use",
                    "powershell": f"{ps_base} --event pre-tool-use",
                    "cwd": ".",
                    "timeoutSec": 5,
                }
            ],
            "postToolUse": [
                {
                    "type": "command",
                    "bash": f"{bash_base} --event post-tool-use",
                    "powershell": f"{ps_base} --event post-tool-use",
                    "cwd": ".",
                    "timeoutSec": 5,
                }
            ],
        },
    }


def _build_antigravity_entry() -> dict[str, object]:
    # Antigravity executes command hooks with CWD set to the directory containing hooks.json.
    return {
        "PreToolUse": [
            {
                "matcher": ANTIGRAVITY_TOOL_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 ./hooks/mk_hook.py --agent antigravity --event pre-tool-use",
                        "timeout": 5,
                    }
                ],
            }
        ],
        "PostToolUse": [
            {
                "matcher": ANTIGRAVITY_TOOL_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 ./hooks/mk_hook.py --agent antigravity --event post-tool-use",
                        "timeout": 5,
                    }
                ],
            }
        ],
    }


def _build_claude_tool_entry(scope: str, script_dest: Path, event_flag: str) -> dict[str, object]:
    if scope == "project":
        cmd = f'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/mk_hook.py --agent claude --event {event_flag}'
    else:
        cmd = f'python3 "{script_dest.resolve().as_posix()}" --agent claude --event {event_flag}'
    return {
        "matcher": CLAUDE_TOOL_MATCHER,
        "hooks": [
            {
                "type": "command",
                "command": cmd,
                "timeout": 5,
            }
        ],
    }


def _is_managed_claude_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    handlers = entry.get("hooks")
    if not isinstance(handlers, list):
        return False
    for handler in handlers:
        if isinstance(handler, dict):
            cmd = handler.get("command")
            if isinstance(cmd, str) and CLAUDE_MANAGED_MARKER in cmd:
                return True
    return False


def _plan_file_write(path: Path, content: bytes, base_root: Path) -> tuple[str, Path, bytes] | None:
    _check_parent_dirs(base_root, path)
    status = path_status(path)
    if status is None:
        return ("CREATE", path, content)
    if not stat.S_ISREG(status.st_mode):
        raise HookGenError(f"expected a regular file: {path}")
    if path.read_bytes() != content:
        return ("UPDATE", path, content)
    return None


def _plan_target_config(
    scope: str,
    target: str,
    script_dest: Path,
    config_dest: Path,
    project_root: Path,
    base_root: Path,
) -> tuple[str, Path, bytes] | None:
    _check_parent_dirs(base_root, config_dest)

    if target == "copilot":
        doc = _build_copilot_config(scope, script_dest, project_root)
        content = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        return _plan_file_write(config_dest, content, base_root)

    if target == "antigravity":
        existing_bytes, existing_doc = _load_existing_json_object(config_dest)
        existing_doc[ANTIGRAVITY_HOOK_NAME] = _build_antigravity_entry()
        content = (json.dumps(existing_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if existing_bytes is None:
            return ("CREATE", config_dest, content)
        if existing_bytes != content:
            return ("UPDATE", config_dest, content)
        return None

    if target == "claude":
        existing_bytes, existing_doc = _load_existing_json_object(config_dest)
        hooks_obj = existing_doc.get("hooks")
        if hooks_obj is None:
            hooks_dict: dict[str, object] = {}
        elif isinstance(hooks_obj, dict):
            hooks_dict = dict(hooks_obj)
        else:
            raise HookGenError(f"existing `hooks` key must be a JSON object: {config_dest}")

        for event_name, event_flag in (
            ("PreToolUse", "pre-tool-use"),
            ("PostToolUse", "post-tool-use"),
        ):
            ev_list_obj = hooks_dict.get(event_name)
            if ev_list_obj is None:
                ev_list: list[object] = []
            elif isinstance(ev_list_obj, list):
                ev_list = list(ev_list_obj)
            else:
                raise HookGenError(f"existing `hooks.{event_name}` key must be a JSON array: {config_dest}")

            managed_entry = _build_claude_tool_entry(scope, script_dest, event_flag)
            updated_list: list[object] = []
            replaced = False
            for item in ev_list:
                if _is_managed_claude_entry(item):
                    if not replaced:
                        updated_list.append(managed_entry)
                        replaced = True
                    continue
                updated_list.append(item)
            if not replaced:
                updated_list.append(managed_entry)
            hooks_dict[event_name] = updated_list

        existing_doc["hooks"] = hooks_dict
        content = (json.dumps(existing_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if existing_bytes is None:
            return ("CREATE", config_dest, content)
        if existing_bytes != content:
            return ("UPDATE", config_dest, content)
        return None

    raise HookGenError(f"unsupported target: {target!r}")


def plan_hooks(
    repo_root: Path,
    scope: str,
    targets: list[str],
    project_root: Path,
    home: Path,
) -> list[tuple[str, Path, bytes]]:
    """Plan CREATE/UPDATE actions for mk-devteam-lite guardrail hooks."""
    if scope not in SCOPES:
        raise HookGenError(f"unsupported scope: {scope!r}")
    src_script = repo_root / "hooks" / "mk_hook.py"
    src_status = path_status(src_script)
    if src_status is None or not stat.S_ISREG(src_status.st_mode):
        raise HookGenError(f"hook engine script not found: {src_script}")
    script_bytes = src_script.read_bytes()

    base_root = project_root if scope == "project" else home
    actions: list[tuple[str, Path, bytes]] = []

    for target in targets:
        if target not in TARGETS:
            raise HookGenError(f"unsupported target: {target!r}")
        script_dest, config_dest = hook_destinations(scope, target, project_root, home)

        if script_dest.resolve() == src_script.resolve():
            raise HookGenError(f"destination script overlaps source script: {script_dest}")

        planned_script = _plan_file_write(script_dest, script_bytes, base_root)
        if planned_script is not None:
            actions.append(planned_script)

        planned_cfg = _plan_target_config(
            scope, target, script_dest, config_dest, project_root, base_root
        )
        if planned_cfg is not None:
            actions.append(planned_cfg)

    return actions


def write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tempname = tempfile.mkstemp(prefix=".hook-gen-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        if os.name != "nt":
            os.chmod(tempname, 0o644)
        os.replace(tempname, path)
    finally:
        if os.path.exists(tempname):
            os.unlink(tempname)


def _parse_targets(raw_list: list[str] | None) -> list[str]:
    if not raw_list:
        return list(TARGETS)
    result: list[str] = []
    for item in raw_list:
        for token in item.split(","):
            key = token.strip().lower()
            if key == "all":
                return list(TARGETS)
            if key not in TARGETS:
                raise HookGenError(f"invalid --target value: {token!r} (expected: {', '.join(TARGETS)})")
            if key not in result:
                result.append(key)
    return result


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=SCOPES, default="project", help="Install scope (default: project)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path.cwd(),
        help="Output project root for --scope project (default: current working directory)",
    )
    parser.add_argument(
        "--target",
        action="append",
        help="Target agent(s): copilot, antigravity, claude, or all (default: all)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying files")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if updates are needed, 0 if up to date, 2 on error",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    if args.dry_run and args.check:
        parser.error("--dry-run and --check are mutually exclusive")

    repo_root = Path(__file__).resolve().parents[2]
    project_root = args.output.expanduser().resolve()
    home = Path.home().resolve()

    try:
        targets = _parse_targets(args.target)
        actions = plan_hooks(repo_root, args.scope, targets, project_root, home)

        for action, path, _ in actions:
            print(f"{action:6} {path}")
        if not actions:
            print("Hooks are up to date.")

        if args.check:
            return 1 if actions else 0
        if args.dry_run:
            return 0

        for _, path, content in actions:
            write_atomic(path, content)

        if args.verbose:
            print(f"Completed: {len(actions)} hook file(s) updated for {', '.join(targets)}.")
        return 0
    except (HookGenError, OSError, UnicodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
