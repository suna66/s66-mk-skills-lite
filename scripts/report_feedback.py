#!/usr/bin/env python3
"""Opt-in local feedback logger for mk-devteam-lite skills and helper scripts.

Maintains a compact Markdown report at `<root>/.s66-agent-report.md` ONLY when
`.s66-agent-report.md` is already listed in `<root>/.gitignore` (unless
`--force` is explicitly passed), keeping non-opted-in repositories clean.

Features:
- Zero-read append/update: deduplicates repeated `(skill, category, summary)`
  entries by incrementing `Count` and refreshing the UTC date.
- Secret & local-path redaction before writing.
- Atomic file writes and symlink refusal.
- `--summarize` mode to aggregate logged entries by skill and category.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import stat
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPORT_FILENAME = ".s66-agent-report.md"
VALID_CATEGORIES = ("bug", "gap", "friction", "trigger")
MAX_FIELD_LEN = 240
DEFAULT_MAX_ENTRIES = 200

HEADER_LINES = (
    "# s66 Agent Skill Feedback Report",
    "",
    "> Local improvement log for `mk-devteam-lite` skills/scripts (keep gitignored; no secrets or client-specific data).",
    "",
    "| Date (UTC) | Skill | Category | Count | Observation / Issue | Suggested Improvement |",
    "| --- | --- | --- | :---: | --- | --- |",
)

SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer|basic|token)\s+)[^\s\"']+"), r"\1<REDACTED>"),
    (re.compile(r"(?i)((?:api[_-]?key|access[_-]?token|secret[_-]?key|password|passwd|client[_-]?secret)\s*[:=]\s*['\"]?)[^\s'\",;]+"), r"\1<REDACTED>"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "<REDACTED_GH_TOKEN>"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "<REDACTED_API_KEY>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<REDACTED_AWS_KEY>"),
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "<REDACTED_PRIVATE_KEY>"),
    (re.compile(r"(?:/Users/|/home/)[^/\s]+/"), "<USER_HOME>/"),
    (re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s]+\\"), r"<USER_HOME>\\"),
)

TABLE_ROW_RE = re.compile(
    r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*`?([^|`]+?)`?\s*\|\s*`?([^|`]+?)`?\s*\|\s*(\d+)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$"
)


def _check_not_link(path: Path) -> os.stat_result | None:
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode) or (
        getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    ):
        raise ValueError(f"refusing symlinked path: {path}")
    return st


def is_report_ignored(root: Path) -> bool:
    gi = root / ".gitignore"
    st = _check_not_link(gi)
    if st is None or not stat.S_ISREG(st.st_mode):
        return False
    try:
        lines = gi.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    entries = {
        ln.strip().lstrip("/")
        for ln in lines
        if ln.strip() and not ln.strip().startswith("#")
    }
    return REPORT_FILENAME in entries


def sanitize_cell(text: str, max_len: int = MAX_FIELD_LEN) -> str:
    cleaned = text
    for pat, repl in SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    cleaned = re.sub(r"[\r\n\t]+", " ", cleaned).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = cleaned.replace("|", "\\|")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned or "-"


def normalize_key(skill: str, category: str, summary: str) -> tuple[str, str, str]:
    norm_summary = re.sub(r"\s+", " ", summary.strip().lower())
    return (skill.strip().lower(), category.strip().lower(), norm_summary)


def parse_entries(report_path: Path) -> list[dict[str, object]]:
    st = _check_not_link(report_path)
    if st is None:
        return []
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"expected regular file: {report_path}")

    entries: list[dict[str, object]] = []
    text = report_path.read_text(encoding="utf-8", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        # Protect escaped pipes while matching columns.
        placeholder = "\x00PIPE\x00"
        safe_line = line.replace("\\|", placeholder)
        m = TABLE_ROW_RE.match(safe_line)
        if not m:
            continue
        entries.append({
            "date": m.group(1),
            "skill": m.group(2).strip(),
            "category": m.group(3).strip(),
            "count": int(m.group(4)),
            "summary": m.group(5).replace(placeholder, "\\|").strip(),
            "suggestion": m.group(6).replace(placeholder, "\\|").strip(),
        })
    return entries


def render_report(entries: list[dict[str, object]]) -> str:
    lines = list(HEADER_LINES)
    for e in entries:
        lines.append(
            f"| {e['date']} | `{e['skill']}` | `{e['category']}` | {e['count']} | {e['summary']} | {e['suggestion']} |"
        )
    return "\n".join(lines) + "\n"


def atomic_write(path: Path, content: str) -> None:
    fd, tempname = tempfile.mkstemp(prefix=".s66-report-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tempname, path)
    finally:
        if os.path.exists(tempname):
            os.unlink(tempname)


def record_feedback(
    root: Path,
    *,
    skill: str,
    category: str,
    summary: str,
    suggestion: str,
    force: bool = False,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    today: str | None = None,
) -> tuple[str, Path]:
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        raise ValueError(f"Root directory does not exist: {resolved_root}")

    report_path = resolved_root / REPORT_FILENAME
    _check_not_link(report_path)

    if not force and not is_report_ignored(resolved_root):
        return "SKIPPED", report_path

    date_str = today or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    clean_skill = re.sub(r"[^a-zA-Z0-9._-]", "", skill.strip()) or "unknown"
    clean_cat = category.strip().lower()
    if clean_cat not in VALID_CATEGORIES:
        raise ValueError(f"Invalid category {category!r}; expected one of: {', '.join(VALID_CATEGORIES)}")
    clean_summary = sanitize_cell(summary)
    if clean_summary == "-":
        raise ValueError("--summary must not be empty")
    clean_suggestion = sanitize_cell(suggestion) if suggestion.strip() else "-"

    entries = parse_entries(report_path)
    target_key = normalize_key(clean_skill, clean_cat, clean_summary)

    updated = False
    for e in entries:
        if normalize_key(str(e["skill"]), str(e["category"]), str(e["summary"])) == target_key:
            e["date"] = date_str
            e["count"] = int(e["count"]) + 1
            if str(e["suggestion"]) == "-" and clean_suggestion != "-":
                e["suggestion"] = clean_suggestion
            updated = True
            break

    if not updated:
        entries.append({
            "date": date_str,
            "skill": clean_skill,
            "category": clean_cat,
            "count": 1,
            "summary": clean_summary,
            "suggestion": clean_suggestion,
        })
        if len(entries) > max_entries:
            # Drop oldest single-occurrence entries first if cap exceeded.
            while len(entries) > max_entries:
                drop_idx = next((i for i, item in enumerate(entries) if int(item["count"]) <= 1), 0)
                entries.pop(drop_idx)

    atomic_write(report_path, render_report(entries))
    return ("UPDATED" if updated else "RECORDED"), report_path


def summarize_report(root: Path) -> str:
    resolved_root = root.resolve()
    report_path = resolved_root / REPORT_FILENAME
    entries = parse_entries(report_path)
    if not entries:
        return f"No feedback entries found in {REPORT_FILENAME}."

    total_events = sum(int(e["count"]) for e in entries)
    by_skill: Counter[str] = Counter()
    by_cat: Counter[str] = Counter()
    for e in entries:
        c = int(e["count"])
        by_skill[str(e["skill"])] += c
        by_cat[str(e["category"])] += c

    top = sorted(entries, key=lambda item: (-int(item["count"]), str(item["date"])), reverse=False)[:10]
    lines = [
        f"# Feedback Summary ({len(entries)} unique items, {total_events} total occurrences)",
        "- by_skill: " + ", ".join(f"{k}({v})" for k, v in by_skill.most_common()),
        "- by_category: " + ", ".join(f"{k}({v})" for k, v in by_cat.most_common()),
        "## Top Items",
    ]
    for e in top:
        lines.append(
            f"- [{e['category']}] `{e['skill']}` (x{e['count']}, {e['date']}): {e['summary']} -> {e['suggestion']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Log or summarize local skill improvement feedback in .s66-agent-report.md (opt-in via .gitignore)."
    )
    parser.add_argument("--root", default=".", help="Project root directory (default: current directory).")
    parser.add_argument("--summarize", action="store_true", help="Print aggregated summary of existing report.")
    parser.add_argument("--skill", help="Skill or script name (e.g., mk-review, mk-auto, pack_diff).")
    parser.add_argument("--category", choices=VALID_CATEGORIES, help="Feedback category.")
    parser.add_argument("--summary", help="Concise, abstracted issue or friction description (no secrets/client data).")
    parser.add_argument("--suggestion", default="", help="Optional actionable improvement suggestion.")
    parser.add_argument("--force", action="store_true", help="Write even if .s66-agent-report.md is not in .gitignore.")
    parser.add_argument("--max-entries", type=int, default=DEFAULT_MAX_ENTRIES, help="Maximum stored unique entries.")
    args = parser.parse_args(argv)

    try:
        root = Path(args.root)
        if args.summarize:
            print(summarize_report(root))
            return 0
        if not args.skill or not args.category or not args.summary:
            parser.error("--skill, --category, and --summary are required unless --summarize is set")
        status, path = record_feedback(
            root,
            skill=args.skill,
            category=args.category,
            summary=args.summary,
            suggestion=args.suggestion,
            force=args.force,
            max_entries=max(10, args.max_entries),
        )
        if status == "SKIPPED":
            print(f"SKIPPED: {REPORT_FILENAME} is not ignored in .gitignore (opt-in disabled).")
        else:
            print(f"{status}: {path.name}")
        return 0
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
