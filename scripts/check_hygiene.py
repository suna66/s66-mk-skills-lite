#!/usr/bin/env python3
"""Lightweight non-LLM hygiene checker for mk-devteam-lite projects.

Checks:
1. `.runner/` is ignored in `.gitignore`
2. Open tickets under `docs/spec/*.md` (reminder + `target_design` path exists)
3. Temporary bootstrap staging under `docs/reverse/` (reminder to delete after promotion)
4. `source_design` paths referenced in `docs/qa/*.md` exist
5. Disallowed legacy/bloat directories are empty or absent
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TARGET_DESIGN_RE = re.compile(r"^\s*[-*]?\s*target_design:\s*([^\r\n]*)", re.MULTILINE)
TARGET_QA_RE = re.compile(r"^\s*[-*]?\s*target_qa:\s*([^\r\n]*)", re.MULTILINE)
SOURCE_DESIGN_RE = re.compile(r"^\s*source_design:\s*([^\r\n]*)", re.MULTILINE)

DISALLOWED_DIRS = (
    "docs/adr",
    "docs/changes",
    "docs/review",
    "docs/issues",
    "docs/qa/executions",
)


def check_gitignore(root: Path) -> list[str]:
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        if (root / ".runner").exists():
            return ["ERROR: .runner/ exists but .gitignore is missing."]
        return ["WARN: .gitignore is missing (add `.runner/` before running mk-tester)."]

    lines = [
        line.strip().lstrip("/")
        for line in gitignore.read_text(encoding="utf-8", errors="replace").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if any(line in {".runner", ".runner/"} for line in lines):
        return []
    level = "ERROR" if (root / ".runner").exists() else "WARN"
    return [f"{level}: .gitignore does not ignore `.runner/`."]


def _resolve_doc_ref(root: Path, ref: str) -> Path | None:
    cleaned = ref.strip().strip("`'\"")
    if not cleaned or cleaned.lower() in {"none", "tbd", "-"}:
        return None
    candidate = (root / cleaned).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _iter_doc_refs(raw: str) -> list[str]:
    text = raw.strip()
    if not text or text.startswith("#"):
        return []
    refs: list[str] = []
    for item in text.split(","):
        cleaned = item.strip().strip("`'\"")
        if not cleaned or cleaned.startswith("#"):
            continue
        cleaned = cleaned.split("#", 1)[0].strip()
        if cleaned:
            refs.append(cleaned)
    return refs


def check_specs(root: Path) -> list[str]:
    findings: list[str] = []
    spec_dir = root / "docs" / "spec"
    if not spec_dir.is_dir():
        return findings

    for spec in sorted(p for p in spec_dir.glob("*.md") if p.is_file()):
        rel = spec.relative_to(root).as_posix()
        findings.append(f"INFO: Open spec ticket remains: {rel} (delete once implemented and approved).")
        text = spec.read_text(encoding="utf-8", errors="replace")
        for match in TARGET_DESIGN_RE.finditer(text):
            for ref in _iter_doc_refs(match.group(1)):
                target = _resolve_doc_ref(root, ref)
                if target is None:
                    continue
                if not target.exists():
                    findings.append(f"ERROR: {rel} references missing target_design: {ref}")
        for match in TARGET_QA_RE.finditer(text):
            for ref in _iter_doc_refs(match.group(1)):
                target = _resolve_doc_ref(root, ref)
                if target is None:
                    continue
                if not target.exists():
                    findings.append(f"ERROR: {rel} references missing target_qa: {ref}")
    return findings


def check_qa(root: Path) -> list[str]:
    findings: list[str] = []
    qa_dir = root / "docs" / "qa"
    if not qa_dir.is_dir():
        return findings

    for qa in sorted(p for p in qa_dir.glob("*.md") if p.is_file()):
        rel = qa.relative_to(root).as_posix()
        text = qa.read_text(encoding="utf-8", errors="replace")
        for match in SOURCE_DESIGN_RE.finditer(text):
            for ref in _iter_doc_refs(match.group(1)):
                target = _resolve_doc_ref(root, ref)
                if target is None:
                    continue
                if not target.exists():
                    findings.append(f"ERROR: {rel} references missing source_design: {ref}")
    return findings


def check_reverse_dir(root: Path) -> list[str]:
    reverse_dir = root / "docs" / "reverse"
    if reverse_dir.is_dir() and any(reverse_dir.iterdir()):
        return [
            "INFO: Temporary bootstrap directory remains: docs/reverse/ "
            "(delete after promoting approved drafts to docs/design/)."
        ]
    return []


def check_disallowed_dirs(root: Path) -> list[str]:
    findings: list[str] = []
    for rel_dir in DISALLOWED_DIRS:
        target = root / rel_dir
        if target.is_dir() and any(target.iterdir()):
            findings.append(f"WARN: Disallowed directory contains files: {rel_dir}/")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Check mk-devteam-lite repository hygiene.")
    parser.add_argument("--root", default=".", help="Target project root directory.")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ERROR: Root directory does not exist: {root}", file=sys.stderr)
        return 2

    findings = [
        *check_gitignore(root),
        *check_specs(root),
        *check_reverse_dir(root),
        *check_qa(root),
        *check_disallowed_dirs(root),
    ]

    if not findings:
        print("OK: mk-devteam-lite hygiene checks passed.")
        return 0

    for line in findings:
        print(line)

    has_error = any(line.startswith("ERROR:") for line in findings)
    return 1 if has_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
