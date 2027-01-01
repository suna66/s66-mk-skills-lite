#!/usr/bin/env python3
"""Deterministic PreToolUse guardrail hook engine for mk-devteam-lite.

Supports GitHub Copilot, Google Antigravity, and Claude Code via thin I/O
adapters around a shared, read-only, Python 3.11+ standard-library policy engine.

Rules enforced:
- HK-01 (deny): Sensitive file access (.env*, private keys, *.tfstate*, etc.)
- HK-02 (deny): Destructive shell commands (git push --force, git reset --hard,
                git clean -f, dangerous rm -rf targets, curl|sh, etc.)
- HK-03 (ask):  Git / GitHub remote mutations (git commit/push/merge/rebase/tag,
                gh issue/pr/release mutations)
- HK-04 (deny): Writes to disallowed bloat directories (docs/adr/, docs/changes/,
                docs/review/, docs/issues/, docs/qa/executions/)
- HK-05 (deny): Writes to .runner/, .chg/, or .s66-agent-report.md when not
                ignored by .gitignore in a Git-managed project
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

AGENTS = ("copilot", "antigravity", "claude")

# ---------------------------------------------------------------------------
# Policy constants (aligned with scripts/pack_diff.py & scripts/check_hygiene.py)
# ---------------------------------------------------------------------------

SENSITIVE_BASENAMES = frozenset({
    ".env",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "id_ecdsa",
})

SENSITIVE_EXEMPT_BASENAMES = frozenset({
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
    ".env.schema",
})

SENSITIVE_SUFFIXES = frozenset({
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".tfstate",
    ".tfstate.backup",
})

DISALLOWED_DIRS = (
    "docs/adr",
    "docs/changes",
    "docs/review",
    "docs/issues",
    "docs/qa/executions",
)

GITIGNORED_EPHEMERAL_DIRS = (".runner", ".chg")
GITIGNORED_EPHEMERAL_FILES = (".s66-agent-report.md",)

SHELL_TOOLS = frozenset({
    "bash",
    "powershell",
    "shell",
    "run_command",
    "execute_command",
    "run_in_terminal",
})

WRITE_TOOLS = frozenset({
    "write",
    "edit",
    "multiedit",
    "notebookedit",
    "write_file",
    "edit_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "create_file",
    "create",
    "insert_edit_into_file",
    "replace_string_in_file",
})

READ_TOOLS = frozenset({
    "read",
    "grep",
    "glob",
    "read_file",
    "view",
    "view_file",
    "view_file_outline",
    "view_code_item",
    "grep_search",
    "find_by_name",
})

# Commands whose positional arguments are file paths that read/modify files
SHELL_FILE_READ_CMDS = frozenset({
    "cat",
    "head",
    "tail",
    "less",
    "more",
    "bat",
    "nl",
    "wc",
    "cut",
    "sort",
    "uniq",
    "base64",
    "xxd",
    "hexdump",
    "strings",
    "source",
    ".",
    "cp",
    "mv",
    "rm",
    "tee",
    "touch",
    "chmod",
    "chown",
    "type",
    "get-content",
    "gc",
})

SHELL_SEARCH_CMDS = frozenset({"grep", "egrep", "fgrep", "rg", "ag"})
SHELL_SCRIPT_FILE_CMDS = frozenset({"sed", "awk"})

SHELL_CREATE_WRITE_CMDS = frozenset({"mkdir", "touch", "tee", "new-item", "ni"})
SHELL_COPY_MOVE_CMDS = frozenset({"cp", "mv", "copy-item", "move-item"})

SHELL_INTERPRETERS = frozenset({
    "sh",
    "bash",
    "zsh",
    "dash",
    "ksh",
    "fish",
    "pwsh",
    "powershell",
})

DANGEROUS_RM_TARGETS = frozenset({
    "/",
    "/*",
    "~",
    "~/",
    "~/*",
    "$home",
    "$home/",
    "$home/*",
    "${home}",
    "${home}/",
    "${home}/*",
    ".",
    "./",
    "..",
    "../",
    "*",
})

GIT_MUTATING_SUBCOMMANDS = frozenset({
    "commit",
    "push",
    "merge",
    "rebase",
    "cherry-pick",
    "revert",
})

GH_MUTATING_ACTIONS: dict[str, frozenset[str]] = {
    "issue": frozenset({"create", "edit", "close", "reopen", "comment", "delete", "transfer"}),
    "pr": frozenset({"create", "edit", "close", "reopen", "comment", "merge", "review", "ready"}),
    "release": frozenset({"create", "edit", "delete", "upload"}),
    "repo": frozenset({"create", "delete", "edit", "archive", "rename"}),
}

HEREDOC_RE = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_-]*)\2")
REDIRECT_RE = re.compile(r"^(?:\d*>>?|\d*<|&>>?)(.+)$")
REDIRECT_OP_ONLY = frozenset({">", ">>", "1>", "1>>", "2>", "2>>", "&>", "&>>", "<"})
WRITE_REDIRECT_PREFIXES = (">", "1>", "2>", "&>")


@dataclass(frozen=True)
class NormalizedEvent:
    agent: str
    tool_name: str
    tool_kind: str  # "shell" | "read" | "write" | "other"
    command: str | None
    paths: tuple[str, ...]
    cwd: Path


@dataclass(frozen=True)
class PolicyDecision:
    decision: str  # "allow" | "ask" | "deny"
    rule_id: str | None = None
    reason: str | None = None


ALLOW = PolicyDecision(decision="allow")


# ---------------------------------------------------------------------------
# Path & repository helpers
# ---------------------------------------------------------------------------


def normalize_posix(raw_path: str) -> str:
    cleaned = raw_path.strip().strip("\"'")
    cleaned = cleaned.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def is_sensitive_path(raw_path: str) -> bool:
    norm = normalize_posix(raw_path)
    if not norm:
        return False
    name = Path(norm).name.lower()
    if not name:
        return False
    if name in SENSITIVE_EXEMPT_BASENAMES:
        return False
    if name in SENSITIVE_BASENAMES:
        return True
    if name.startswith(".env."):
        return True
    if any(name.endswith(sfx) for sfx in SENSITIVE_SUFFIXES):
        return True
    if ".tfstate." in name:
        return True
    return False


def find_repo_root(cwd: Path) -> Path:
    current = cwd.resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return current


def to_repo_relative(raw_path: str, cwd: Path, repo_root: Path) -> str | None:
    cleaned = raw_path.strip().strip("\"'")
    if not cleaned:
        return None
    norm = cleaned.replace("\\", "/")
    p = Path(norm)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(repo_root.resolve())
            return rel.as_posix()
        except (ValueError, OSError):
            return None
    try:
        resolved = (cwd / p).resolve()
        rel = resolved.relative_to(repo_root.resolve())
        return rel.as_posix()
    except (ValueError, OSError):
        while norm.startswith("./"):
            norm = norm[2:]
        return norm.lstrip("/")


def matches_disallowed_dir(rel_path: str) -> str | None:
    norm = rel_path.strip("/").lower()
    for d in DISALLOWED_DIRS:
        if norm == d or norm.startswith(f"{d}/"):
            return d
    return None


def _read_gitignore_entries(repo_root: Path) -> set[str] | None:
    gi = repo_root / ".gitignore"
    if not gi.is_file() or gi.is_symlink():
        return None
    try:
        lines = gi.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    return {
        ln.strip().lstrip("/")
        for ln in lines
        if ln.strip() and not ln.strip().startswith("#")
    }


def check_unignored_ephemeral(rel_path: str, repo_root: Path) -> str | None:
    """Return missing .gitignore entry name if rel_path targets an unignored ephemeral path."""
    norm = rel_path.strip("/")
    target_entry: str | None = None
    for dirname in GITIGNORED_EPHEMERAL_DIRS:
        if norm == dirname or norm.startswith(f"{dirname}/"):
            target_entry = f"{dirname}/"
            break
    if target_entry is None:
        for filename in GITIGNORED_EPHEMERAL_FILES:
            if norm == filename:
                target_entry = filename
                break
    if target_entry is None:
        return None

    # Enforce only in Git repos or directories that already use a .gitignore file.
    has_git = (repo_root / ".git").exists()
    entries = _read_gitignore_entries(repo_root)
    if not has_git and entries is None:
        return None

    if entries is None:
        return target_entry

    bare = target_entry.rstrip("/")
    if target_entry.endswith("/"):
        if bare in entries or target_entry in entries:
            return None
    else:
        if bare in entries:
            return None
    return target_entry


# ---------------------------------------------------------------------------
# Shell parsing helpers (heredoc-safe, false-positive resistant)
# ---------------------------------------------------------------------------


def strip_heredoc_bodies(command: str) -> str:
    """Keep command lines while stripping heredoc payload bodies."""
    lines = command.splitlines()
    kept: list[str] = []
    pending_delims: list[tuple[str, bool]] = []

    for line in lines:
        if pending_delims:
            delim, strip_tabs = pending_delims[0]
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate.strip() == delim:
                pending_delims.pop(0)
            continue

        kept.append(line)
        for m in HEREDOC_RE.finditer(line):
            strip_tabs = m.group(1) == "-"
            delim = m.group(3)
            pending_delims.append((delim, strip_tabs))

    return "\n".join(kept)


def split_shell_segments(command_no_heredoc: str) -> list[tuple[str, list[str]]]:
    """Split a shell command into (connector_before, tokens) segments.

    Connectors are '', '&&', '||', ';', '|', '\\n'.
    """
    segments: list[tuple[str, list[str]]] = []
    buf: list[str] = []
    connector = ""
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(command_no_heredoc)

    def flush(next_conn: str) -> None:
        nonlocal connector
        chunk = "".join(buf).strip()
        buf.clear()
        if chunk:
            tokens = _safe_shlex_split(chunk)
            if tokens:
                segments.append((connector, tokens))
        connector = next_conn

    while i < n:
        ch = command_no_heredoc[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            buf.append(ch)
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue

        if not in_single and not in_double:
            two = command_no_heredoc[i : i + 2]
            if two in {"&&", "||"}:
                flush(two)
                i += 2
                continue
            if ch in {";", "|", "\n"}:
                flush(ch)
                i += 1
                continue

        buf.append(ch)
        i += 1

    flush("")
    return segments


def _safe_shlex_split(chunk: str) -> list[str]:
    try:
        return shlex.split(chunk, posix=True)
    except ValueError:
        return chunk.split()


def _extract_redirections_and_args(tokens: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Return (cmd_tokens, read_redirect_targets, write_redirect_targets)."""
    cmd_tokens: list[str] = []
    read_targets: list[str] = []
    write_targets: list[str] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok in REDIRECT_OP_ONLY:
            if i + 1 < n:
                target = tokens[i + 1]
                if tok.startswith("<"):
                    read_targets.append(target)
                else:
                    write_targets.append(target)
                i += 2
                continue
            i += 1
            continue

        # Skip heredoc tokens like <<EOF or <<-EOF
        if tok.startswith("<<"):
            if tok in {"<<", "<<-"} and i + 1 < n:
                i += 2
            else:
                i += 1
            continue

        m = REDIRECT_RE.match(tok)
        if m:
            target = m.group(1)
            if tok.startswith("<") or re.match(r"^\d+<", tok):
                read_targets.append(target)
            elif any(tok.startswith(p) for p in WRITE_REDIRECT_PREFIXES) or re.match(r"^\d+>", tok):
                write_targets.append(target)
            i += 1
            continue

        cmd_tokens.append(tok)
        i += 1

    return cmd_tokens, read_targets, write_targets


def _strip_env_and_wrappers(cmd_tokens: list[str]) -> list[str]:
    """Strip leading KEY=VAL env assignments and sudo/env/command wrappers."""
    idx = 0
    n = len(cmd_tokens)
    while idx < n:
        tok = cmd_tokens[idx]
        if "=" in tok and not tok.startswith("-") and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            idx += 1
            continue
        if tok in {"sudo", "env", "command", "nohup", "time"}:
            idx += 1
            # Skip short options attached to wrapper (e.g. sudo -u root)
            while idx < n and cmd_tokens[idx].startswith("-"):
                opt = cmd_tokens[idx]
                idx += 1
                if opt in {"-u", "-g"} and idx < n:
                    idx += 1
            continue
        break
    return cmd_tokens[idx:]


def _positional_args(args: list[str], *, value_flags: frozenset[str] = frozenset()) -> list[str]:
    pos: list[str] = []
    i = 0
    after_double_dash = False
    while i < len(args):
        tok = args[i]
        if after_double_dash:
            pos.append(tok)
            i += 1
            continue
        if tok == "--":
            after_double_dash = True
            i += 1
            continue
        if tok.startswith("-"):
            if tok in value_flags and i + 1 < len(args):
                i += 2
            else:
                i += 1
            continue
        pos.append(tok)
        i += 1
    return pos


# ---------------------------------------------------------------------------
# Policy engine (pure evaluation functions)
# ---------------------------------------------------------------------------


def _pick_stricter(a: PolicyDecision, b: PolicyDecision) -> PolicyDecision:
    rank = {"allow": 0, "ask": 1, "deny": 2}
    return a if rank[a.decision] >= rank[b.decision] else b


def _check_paths_for_hk01_04_05(
    paths: tuple[str, ...] | list[str],
    *,
    is_write: bool,
    cwd: Path,
    repo_root: Path,
) -> PolicyDecision:
    best = ALLOW
    for raw in paths:
        if is_sensitive_path(raw):
            return PolicyDecision(
                decision="deny",
                rule_id="HK-01",
                reason=f"Access to sensitive file is blocked by policy: {Path(normalize_posix(raw)).name}",
            )
        if is_write:
            rel = to_repo_relative(raw, cwd, repo_root)
            if rel is not None:
                disallowed = matches_disallowed_dir(rel)
                if disallowed is not None:
                    return PolicyDecision(
                        decision="deny",
                        rule_id="HK-04",
                        reason=(
                            f"Writing under disallowed directory `{disallowed}/` is blocked "
                            "(see docs/artifact-dictionary.md)."
                        ),
                    )
                missing_gi = check_unignored_ephemeral(rel, repo_root)
                if missing_gi is not None:
                    best = _pick_stricter(
                        best,
                        PolicyDecision(
                            decision="deny",
                            rule_id="HK-05",
                            reason=(
                                f"Refusing write to `{rel}` because `{missing_gi}` is not ignored "
                                "in .gitignore. Ask the user to approve adding it first."
                            ),
                        ),
                    )
    return best


def _check_git_command(args: list[str]) -> PolicyDecision:
    # Skip git global options such as -C <dir>, -c k=v, --git-dir <dir>, --no-pager
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opt = args[i]
        if opt in {"-C", "-c", "--git-dir", "--work-tree", "--namespace"} and i + 1 < len(args):
            i += 2
        else:
            i += 1
    if i >= len(args):
        return ALLOW

    subcmd = args[i].lower()
    rest = args[i + 1 :]
    rest_lower = [t.lower() for t in rest]

    # HK-02: Destructive git operations
    if subcmd == "push":
        for tok in rest_lower:
            if tok in {"--force", "-f"} or tok.startswith("--force-with-lease"):
                return PolicyDecision(
                    decision="deny",
                    rule_id="HK-02",
                    reason="Destructive `git push --force` is blocked by policy.",
                )
            if re.match(r"^-[a-z]*f[a-z]*$", tok):
                return PolicyDecision(
                    decision="deny",
                    rule_id="HK-02",
                    reason="Destructive `git push -f` is blocked by policy.",
                )
        return PolicyDecision(
            decision="ask",
            rule_id="HK-03",
            reason="Explicit user approval is required before running `git push`.",
        )

    if subcmd == "reset" and "--hard" in rest_lower:
        return PolicyDecision(
            decision="deny",
            rule_id="HK-02",
            reason="Destructive `git reset --hard` is blocked by policy.",
        )

    if subcmd == "clean":
        for tok in rest_lower:
            if tok == "--force" or re.match(r"^-[a-z]*f[a-z]*$", tok):
                return PolicyDecision(
                    decision="deny",
                    rule_id="HK-02",
                    reason="Destructive `git clean -f` is blocked by policy.",
                )

    # HK-03: Standard git mutations requiring explicit approval
    if subcmd in GIT_MUTATING_SUBCOMMANDS:
        return PolicyDecision(
            decision="ask",
            rule_id="HK-03",
            reason=f"Explicit user approval is required before running `git {subcmd}`.",
        )

    if subcmd == "tag":
        # Allow listing/verifying tags; ask on create/delete
        read_only_flags = {"-l", "--list", "-v", "--verify"}
        if not rest_lower or any(t in read_only_flags for t in rest_lower):
            return ALLOW
        return PolicyDecision(
            decision="ask",
            rule_id="HK-03",
            reason="Explicit user approval is required before creating or deleting a git tag.",
        )

    if subcmd == "branch":
        for tok in rest:
            if tok in {"-d", "-D", "--delete", "-m", "-M", "--move"}:
                return PolicyDecision(
                    decision="ask",
                    rule_id="HK-03",
                    reason="Explicit user approval is required before modifying or deleting a git branch.",
                )

    return ALLOW


def _check_gh_command(args: list[str]) -> PolicyDecision:
    pos = _positional_args(args, value_flags=frozenset({"-R", "--repo"}))
    if len(pos) < 2:
        return ALLOW
    group, action = pos[0].lower(), pos[1].lower()
    if group in GH_MUTATING_ACTIONS and action in GH_MUTATING_ACTIONS[group]:
        return PolicyDecision(
            decision="ask",
            rule_id="HK-03",
            reason=f"Explicit user approval is required before remote GitHub mutation `gh {group} {action}`.",
        )
    return ALLOW


def _check_rm_command(args: list[str]) -> PolicyDecision:
    has_recursive = False
    has_force = False
    targets: list[str] = []
    after_dd = False
    for tok in args:
        if after_dd:
            targets.append(tok)
            continue
        if tok == "--":
            after_dd = True
            continue
        if tok.startswith("--"):
            low = tok.lower()
            if low == "--recursive":
                has_recursive = True
            elif low == "--force":
                has_force = True
            continue
        if tok.startswith("-") and len(tok) > 1:
            flags = tok[1:]
            if "r" in flags or "R" in flags:
                has_recursive = True
            if "f" in flags:
                has_force = True
            continue
        targets.append(tok)

    if has_recursive and has_force:
        for tgt in targets:
            norm = tgt.strip().replace("\\", "/").lower()
            if norm in DANGEROUS_RM_TARGETS or re.match(r"^[a-z]:/?\*?$", norm):
                return PolicyDecision(
                    decision="deny",
                    rule_id="HK-02",
                    reason=f"Destructive `rm -rf` on dangerous target `{tgt}` is blocked by policy.",
                )
    return ALLOW


def _check_shell_command(command: str, cwd: Path, repo_root: Path) -> PolicyDecision:
    stripped = strip_heredoc_bodies(command)
    segments = split_shell_segments(stripped)
    best = ALLOW
    prev_cmd: str | None = None

    for connector, tokens in segments:
        cmd_tokens, read_redirs, write_redirs = _extract_redirections_and_args(tokens)

        # Check redirection targets for HK-01 / HK-04 / HK-05
        if read_redirs:
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(read_redirs, is_write=False, cwd=cwd, repo_root=repo_root),
            )
        if write_redirs:
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(write_redirs, is_write=True, cwd=cwd, repo_root=repo_root),
            )

        unwrapped = _strip_env_and_wrappers(cmd_tokens)
        if not unwrapped:
            prev_cmd = None
            continue

        cmd_name = Path(unwrapped[0].replace("\\", "/")).name.lower()
        cmd_args = unwrapped[1:]

        # HK-02: curl/wget piped directly into a shell interpreter
        if connector == "|" and prev_cmd in {"curl", "wget"} and cmd_name in SHELL_INTERPRETERS:
            return PolicyDecision(
                decision="deny",
                rule_id="HK-02",
                reason=f"Piping remote content (`{prev_cmd} | {cmd_name}`) directly into a shell is blocked.",
            )

        # HK-02: disk overwrite commands
        if cmd_name.startswith("mkfs") or (
            cmd_name == "dd" and any(a.lower().startswith("of=/dev/") for a in cmd_args)
        ):
            return PolicyDecision(
                decision="deny",
                rule_id="HK-02",
                reason=f"Destructive low-level disk command `{cmd_name}` is blocked by policy.",
            )

        if cmd_name == "git":
            best = _pick_stricter(best, _check_git_command(cmd_args))
        elif cmd_name == "gh":
            best = _pick_stricter(best, _check_gh_command(cmd_args))
        elif cmd_name == "rm":
            best = _pick_stricter(best, _check_rm_command(cmd_args))

        # HK-01: Sensitive file arguments in shell file commands
        if cmd_name in SHELL_FILE_READ_CMDS:
            value_flags = frozenset({"-n", "-c", "-d", "-f", "-t", "-o", "-m"})
            pos = _positional_args(cmd_args, value_flags=value_flags)
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(pos, is_write=False, cwd=cwd, repo_root=repo_root),
            )
        elif cmd_name in SHELL_SEARCH_CMDS:
            has_explicit_pattern = any(
                a in {"-e", "--regexp", "-f", "--file"} or a.startswith("--regexp=")
                for a in cmd_args
            )
            pos = _positional_args(
                cmd_args,
                value_flags=frozenset({"-e", "--regexp", "-f", "--file", "-m", "-A", "-B", "-C", "-g", "-t"}),
            )
            file_args = pos if has_explicit_pattern else pos[1:]
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(file_args, is_write=False, cwd=cwd, repo_root=repo_root),
            )
        elif cmd_name in SHELL_SCRIPT_FILE_CMDS:
            has_explicit_script = any(a in {"-e", "-f", "--expression", "--file"} for a in cmd_args)
            pos = _positional_args(
                cmd_args,
                value_flags=frozenset({"-e", "-f", "--expression", "--file", "-F", "-v"}),
            )
            file_args = pos if has_explicit_script else pos[1:]
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(file_args, is_write=False, cwd=cwd, repo_root=repo_root),
            )

        # HK-04 & HK-05: Write/create target paths in shell commands
        if cmd_name in SHELL_CREATE_WRITE_CMDS:
            pos = _positional_args(cmd_args, value_flags=frozenset({"-m", "-t"}))
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(pos, is_write=True, cwd=cwd, repo_root=repo_root),
            )
        elif cmd_name in SHELL_COPY_MOVE_CMDS:
            target_dir_flags = []
            for idx, arg in enumerate(cmd_args):
                if arg in {"-t", "--target-directory"} and idx + 1 < len(cmd_args):
                    target_dir_flags.append(cmd_args[idx + 1])
            pos = _positional_args(cmd_args, value_flags=frozenset({"-t", "--target-directory"}))
            dest_targets = target_dir_flags or (pos[-1:] if len(pos) >= 2 else [])
            best = _pick_stricter(
                best,
                _check_paths_for_hk01_04_05(dest_targets, is_write=True, cwd=cwd, repo_root=repo_root),
            )

        if best.decision == "deny":
            return best
        prev_cmd = cmd_name

    return best


def evaluate_event(event: NormalizedEvent) -> PolicyDecision:
    repo_root = find_repo_root(event.cwd)
    if event.tool_kind == "shell":
        if not event.command:
            return ALLOW
        return _check_shell_command(event.command, event.cwd, repo_root)
    if event.tool_kind == "write":
        return _check_paths_for_hk01_04_05(event.paths, is_write=True, cwd=event.cwd, repo_root=repo_root)
    if event.tool_kind == "read":
        return _check_paths_for_hk01_04_05(event.paths, is_write=False, cwd=event.cwd, repo_root=repo_root)
    return ALLOW


# ---------------------------------------------------------------------------
# Agent adapters (stdin normalization & stdout formatting)
# ---------------------------------------------------------------------------


def _classify_tool(tool_name: str) -> str:
    low = tool_name.strip().lower()
    if low in SHELL_TOOLS:
        return "shell"
    if low in WRITE_TOOLS:
        return "write"
    if low in READ_TOOLS:
        return "read"
    return "other"


def _extract_command(args: dict[str, Any]) -> str | None:
    for key in ("command", "CommandLine", "cmd", "script"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return None


def _extract_paths(args: dict[str, Any]) -> tuple[str, ...]:
    found: list[str] = []
    for key in (
        "file_path",
        "path",
        "Path",
        "TargetFile",
        "target_file",
        "AbsolutePath",
        "filePath",
        "notebook_path",
        "SearchPath",
        "DirectoryPath",
    ):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val)
    for list_key in ("paths", "files"):
        val = args.get(list_key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    found.append(item)
    return tuple(found)


def parse_stdin_payload(agent: str, payload: dict[str, Any]) -> NormalizedEvent:
    raw_cwd = payload.get("cwd")
    if not isinstance(raw_cwd, str) or not raw_cwd.strip():
        ws = payload.get("workspacePaths")
        if isinstance(ws, list) and ws and isinstance(ws[0], str):
            raw_cwd = ws[0]
        else:
            raw_cwd = os.getcwd()
    cwd = Path(raw_cwd)

    tool_name = ""
    args: dict[str, Any] = {}

    if agent == "antigravity":
        tc = payload.get("toolCall")
        if isinstance(tc, dict):
            tool_name = str(tc.get("name") or "")
            raw_args = tc.get("args")
            if isinstance(raw_args, dict):
                args = raw_args
    elif agent == "copilot":
        tool_name = str(payload.get("toolName") or payload.get("tool_name") or "")
        raw_args = payload.get("toolArgs") if "toolArgs" in payload else payload.get("tool_input")
        if isinstance(raw_args, str):
            try:
                parsed = json.loads(raw_args)
                if isinstance(parsed, dict):
                    args = parsed
            except json.JSONDecodeError:
                args = {}
        elif isinstance(raw_args, dict):
            args = raw_args
    elif agent == "claude":
        tool_name = str(payload.get("tool_name") or "")
        raw_args = payload.get("tool_input")
        if isinstance(raw_args, dict):
            args = raw_args

    tool_kind = _classify_tool(tool_name)
    command = _extract_command(args) if tool_kind == "shell" else None
    paths = _extract_paths(args) if tool_kind in {"read", "write"} else ()
    return NormalizedEvent(
        agent=agent,
        tool_name=tool_name,
        tool_kind=tool_kind,
        command=command,
        paths=paths,
        cwd=cwd,
    )


def format_output(agent: str, result: PolicyDecision) -> dict[str, Any]:
    if result.decision == "allow":
        if agent == "antigravity":
            return {"decision": "allow"}
        return {}

    msg = f"[{result.rule_id}] {result.reason}" if result.rule_id else (result.reason or "Blocked by policy.")

    if agent == "antigravity":
        ag_decision = "force_ask" if result.decision == "ask" else "deny"
        return {"decision": ag_decision, "reason": msg}

    if agent == "copilot":
        return {
            "permissionDecision": result.decision,
            "permissionDecisionReason": msg,
        }

    if agent == "claude":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": result.decision,
                "permissionDecisionReason": msg,
            }
        }

    return {}


def process_json_text(agent: str, raw_stdin: str) -> dict[str, Any]:
    text = raw_stdin.strip()
    if not text:
        return format_output(agent, ALLOW)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return format_output(agent, ALLOW)
    if not isinstance(payload, dict):
        return format_output(agent, ALLOW)
    event = parse_stdin_payload(agent, payload)
    decision = evaluate_event(event)
    return format_output(agent, decision)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="mk-devteam-lite PreToolUse guardrail hook")
    parser.add_argument("--agent", choices=AGENTS, required=True, help="Target AI coding agent")
    args = parser.parse_args(argv)

    raw_stdin = sys.stdin.read()
    output = process_json_text(args.agent, raw_stdin)
    sys.stdout.write(json.dumps(output, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
