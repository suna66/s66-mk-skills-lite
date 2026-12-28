"""Root-confined document loader and hash-validated in-memory cache."""

from __future__ import annotations

from collections import OrderedDict
from fnmatch import fnmatch
import os
from pathlib import Path
import threading

from markdown_analysis_mcp.config import AppConfig
from markdown_analysis_mcp.models import DocumentRecord
from markdown_analysis_mcp.parser import parse_document


def _matches_any(rel_posix: str, patterns: tuple[str, ...]) -> bool:
    name = rel_posix.rsplit("/", 1)[-1]
    for pattern in patterns:
        norm = pattern.replace("\\", "/")
        if fnmatch(rel_posix, norm):
            return True
        if norm.startswith("**/") and fnmatch(name, norm[3:]):
            return True
        if norm.endswith("/**"):
            prefix = norm[:-3]
            if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return True
    return False


class DocumentIndex:
    """Thread-safe, read-only document index confined to project.root."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.root = config.project.root.resolve()
        self._lock = threading.RLock()
        self._cache: OrderedDict[str, DocumentRecord] = OrderedDict()

    def resolve_safe_path(self, rel_path: str) -> Path:
        """Resolve a user-supplied relative path and reject any escape outside root."""
        if not rel_path or not isinstance(rel_path, str):
            raise ValueError("Path must be a non-empty string")
        cleaned = rel_path.replace("\\", "/").strip()
        if "\x00" in cleaned:
            raise ValueError("Null byte in path is not allowed")
        candidate = Path(cleaned)
        if candidate.is_absolute() or re_is_windows_drive(cleaned):
            raise ValueError(f"Absolute paths are forbidden: {rel_path}")
        if any(part == ".." for part in candidate.parts):
            raise ValueError(f"Parent traversal is forbidden: {rel_path}")
        resolved = (self.root / candidate).resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError(f"Path escapes project root: {rel_path}")
        return resolved

    def to_relative_posix(self, path: Path) -> str:
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError(f"Path escapes project root: {path}")
        return resolved.relative_to(self.root).as_posix()

    def is_allowed_file(self, rel_posix: str) -> bool:
        if _matches_any(rel_posix, self.config.project.exclude):
            return False
        return _matches_any(rel_posix, self.config.project.include)

    def iter_files(self, paths: list[str] | None = None) -> list[str]:
        """List allowed Markdown files under the given root-relative paths."""
        targets = paths if paths else ["."]
        seen: set[str] = set()
        results: list[str] = []

        for target in targets:
            resolved = self.resolve_safe_path(target)
            if not resolved.exists():
                continue
            if resolved.is_file():
                rel = self.to_relative_posix(resolved)
                if self.is_allowed_file(rel) and rel not in seen:
                    seen.add(rel)
                    results.append(rel)
                continue
            for dirpath, dirnames, filenames in os.walk(resolved, followlinks=False):
                current_dir = Path(dirpath)
                kept_dirs: list[str] = []
                for dname in sorted(dirnames):
                    sub = current_dir / dname
                    if sub.is_symlink():
                        continue
                    try:
                        sub_rel = self.to_relative_posix(sub)
                    except ValueError:
                        continue
                    if _matches_any(sub_rel + "/", self.config.project.exclude) or _matches_any(
                        sub_rel, self.config.project.exclude
                    ):
                        continue
                    kept_dirs.append(dname)
                dirnames[:] = kept_dirs

                for fname in sorted(filenames):
                    fpath = current_dir / fname
                    if fpath.is_symlink():
                        continue
                    try:
                        f_resolved = fpath.resolve()
                        if not f_resolved.is_relative_to(self.root):
                            continue
                        rel = f_resolved.relative_to(self.root).as_posix()
                    except (OSError, ValueError):
                        continue
                    if rel in seen or not self.is_allowed_file(rel):
                        continue
                    seen.add(rel)
                    results.append(rel)
        return sorted(results)

    def get_document(self, rel_path: str) -> DocumentRecord:
        """Load and cache a single document, refreshing automatically on change."""
        resolved = self.resolve_safe_path(rel_path)
        rel_posix = self.to_relative_posix(resolved)
        if not self.is_allowed_file(rel_posix):
            raise ValueError(f"File is excluded or unsupported: {rel_posix}")
        if not resolved.is_file():
            raise FileNotFoundError(f"Document not found: {rel_posix}")
        stat = resolved.stat()
        if stat.st_size > self.config.security.max_file_bytes:
            raise ValueError(
                f"File exceeds size limit ({self.config.security.max_file_bytes} bytes): {rel_posix}"
            )

        with self._lock:
            cached = self._cache.get(rel_posix)
            if (
                self.config.cache.enabled
                and cached is not None
                and cached.mtime_ns == stat.st_mtime_ns
                and cached.file_size == stat.st_size
            ):
                self._cache.move_to_end(rel_posix)
                return cached

        with resolved.open("r", encoding="utf-8", errors="replace") as handle:
            raw_text = handle.read()

        doc = parse_document(
            file_path=rel_posix,
            raw_text=raw_text,
            mtime_ns=stat.st_mtime_ns,
            file_size=stat.st_size,
            config=self.config,
        )

        if self.config.cache.enabled:
            with self._lock:
                self._cache[rel_posix] = doc
                self._cache.move_to_end(rel_posix)
                while len(self._cache) > self.config.cache.max_entries:
                    self._cache.popitem(last=False)
        return doc

    def get_documents(self, paths: list[str] | None = None) -> tuple[list[DocumentRecord], list[str]]:
        """Load all allowed documents under paths, returning (docs, skipped_errors)."""
        docs: list[DocumentRecord] = []
        errors: list[str] = []
        for rel in self.iter_files(paths):
            try:
                docs.append(self.get_document(rel))
            except (OSError, ValueError) as exc:
                errors.append(f"{rel}: {exc}")
        return docs, errors


def re_is_windows_drive(path_str: str) -> bool:
    return len(path_str) >= 2 and path_str[1] == ":" and path_str[0].isalpha()
