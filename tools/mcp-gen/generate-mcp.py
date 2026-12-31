#!/usr/bin/env python3
"""Copy MCP server bundles from mcp-server/ into a target project directory."""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
import tomllib
from collections.abc import Iterator
from fnmatch import fnmatch
from pathlib import Path

EXCLUDED_DIRS = frozenset({
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".tox",
    ".cache",
    "build",
    "dist",
    "htmlcov",
    "tests",
    "evaluation",
})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo", ".pyd"})
EXCLUDED_FILE_PATTERNS = (
    "test_*.py",
    "*_test.py",
    ".DS_Store",
    "Thumbs.db",
    ".coverage",
    ".coverage.*",
    ".env",
    ".env.*",
    "md-analysis.md",
)
COPILOT_CLI_CONFIG_PATH = Path(".github/mcp.json")
VSCODE_CONFIG_PATH = Path(".vscode/mcp.json")
ANTIGRAVITY_CONFIG_PATH = Path(".agents/mcp_config.json")


class McpGenError(Exception):
    pass


def path_status(path: Path) -> os.stat_result | None:
    try:
        status = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(status.st_mode) or (
        getattr(status, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    ):
        raise McpGenError(f"refusing linked path: {path}")
    return status


def is_excluded_dir(name: str) -> bool:
    return name in EXCLUDED_DIRS or name.endswith(".egg-info")


def is_excluded_file(path: Path) -> bool:
    if path.suffix in EXCLUDED_SUFFIXES:
        return True
    return any(fnmatch(path.name, pat) for pat in EXCLUDED_FILE_PATTERNS)


def is_mcp_bundle(directory: Path) -> bool:
    """Return True when directory looks like an MCP server bundle."""
    if (directory / "pyproject.toml").is_file():
        return True
    return any(
        p.is_file() and p.suffix == ".py" and not is_excluded_file(p)
        for p in directory.iterdir()
    )


def bundle_files(directory: Path) -> Iterator[Path]:
    for path in sorted(directory.iterdir()):
        status = path_status(path)
        if status is None:
            raise McpGenError(f"MCP path disappeared: {path}")
        if stat.S_ISDIR(status.st_mode):
            if is_excluded_dir(path.name):
                continue
            yield from bundle_files(path)
        elif stat.S_ISREG(status.st_mode):
            if is_excluded_file(path):
                continue
            yield path
        else:
            raise McpGenError(f"unsupported MCP file type: {path}")


def discover_bundles(source_dir: Path) -> list[Path]:
    status = path_status(source_dir)
    if status is None or not stat.S_ISDIR(status.st_mode):
        raise McpGenError(f"mcp-server directory not found: {source_dir}")
    bundles: list[Path] = []
    for entry in sorted(source_dir.iterdir()):
        entry_status = path_status(entry)
        if entry_status is None or not stat.S_ISDIR(entry_status.st_mode):
            continue
        if is_excluded_dir(entry.name) or entry.name.startswith("."):
            continue
        if is_mcp_bundle(entry):
            bundles.append(entry)
    return bundles


def _is_windows_drive_path(path_str: str) -> bool:
    return len(path_str) >= 2 and path_str[1] == ":" and path_str[0].isalpha()


def validate_target_dir(target_dir: str) -> Path:
    cleaned = target_dir.replace("\\", "/").strip()
    if not cleaned or "\x00" in cleaned:
        raise McpGenError("target directory must not be empty")
    if _is_windows_drive_path(cleaned):
        raise McpGenError(f"target directory must be a safe relative path: {target_dir!r}")
    rel = Path(cleaned)
    if rel.is_absolute() or any(part == ".." for part in rel.parts):
        raise McpGenError(f"target directory must be a safe relative path: {target_dir!r}")
    clean_parts = [part for part in rel.parts if part not in {"", "."}]
    if not clean_parts:
        raise McpGenError(f"target directory must be a subdirectory, not project root: {target_dir!r}")
    return Path(*clean_parts)


def build_server_args(bundle: Path, target_dir: Path) -> list[str]:
    """Build uv stdio command args for a discovered MCP server bundle."""
    rel_bundle = (target_dir / bundle.name).as_posix()
    pyproject = bundle / "pyproject.toml"
    if pyproject.is_file():
        with pyproject.open("rb") as handle:
            data = tomllib.load(handle)
        mcp_gen_cfg = data.get("tool", {}).get("mcp-gen", {})
        if not isinstance(mcp_gen_cfg, dict):
            mcp_gen_cfg = {}
        scripts = data.get("project", {}).get("scripts", {})
        if isinstance(scripts, dict) and scripts:
            preferred_script = mcp_gen_cfg.get("script")
            if isinstance(preferred_script, str) and preferred_script in scripts:
                script_name = preferred_script
            else:
                script_name = sorted(scripts.keys())[0]
            args = ["run", "--project", rel_bundle, str(script_name)]
            extra_args = mcp_gen_cfg.get("extra-args", [])
            if isinstance(extra_args, list):
                for item in extra_args:
                    args.append(str(item).replace("{bundle_dir}", rel_bundle))
            return args
    py_files = sorted(
        p for p in bundle.iterdir()
        if p.is_file() and p.suffix == ".py" and not is_excluded_file(p)
    )
    if not py_files:
        raise McpGenError(f"no runnable Python entrypoint found in {bundle}")
    preferred = next(
        (p for p in py_files if p.name.endswith("_mcp.py") or p.name == "server.py"),
        py_files[0],
    )
    return ["run", "--script", f"{rel_bundle}/{preferred.name}"]


def plan_config_file(
    output_root: Path,
    relative_path: Path,
    top_key: str,
    new_entries: dict[str, dict[str, object]],
) -> tuple[str, Path, bytes] | None:
    """Plan CREATE/UPDATE for an MCP JSON config file, preserving unrelated entries."""
    for parent in reversed(relative_path.parents):
        directory = output_root / parent
        if directory == output_root:
            continue
        status = path_status(directory)
        if status is not None and not stat.S_ISDIR(status.st_mode):
            raise McpGenError(f"expected a config directory: {directory}")

    destination = output_root / relative_path
    status = path_status(destination)
    existing_bytes: bytes | None = None
    existing_doc: dict[str, object] = {}

    if status is not None:
        if not stat.S_ISREG(status.st_mode):
            raise McpGenError(f"expected a regular config file: {destination}")
        existing_bytes = destination.read_bytes()
        try:
            loaded = json.loads(existing_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise McpGenError(f"existing config is not valid JSON: {destination}") from exc
        if not isinstance(loaded, dict):
            raise McpGenError(f"existing config root must be a JSON object: {destination}")
        existing_doc = loaded

    section = existing_doc.get(top_key)
    if section is None:
        merged: dict[str, object] = {}
    elif isinstance(section, dict):
        merged = dict(section)
    else:
        raise McpGenError(f"existing config key {top_key!r} must be an object: {destination}")

    merged.update(new_entries)
    existing_doc[top_key] = merged
    content = (json.dumps(existing_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    if existing_bytes is None:
        return ("CREATE", relative_path, content)
    if existing_bytes != content:
        return ("UPDATE", relative_path, content)
    return None


def plan_mcp_copies(
    source_root: Path,
    output_root: Path,
    *,
    target_dir: Path,
    selected_names: tuple[str, ...] | None = None,
) -> tuple[list[tuple[str, Path, bytes]], list[str]]:
    source = source_root / "mcp-server"
    available = discover_bundles(source)
    if not available:
        raise McpGenError(f"no MCP server bundles found under {source}")

    dest_base = (output_root / target_dir).resolve()
    src_resolved = source.resolve()
    if dest_base == src_resolved or dest_base.is_relative_to(src_resolved):
        raise McpGenError(f"destination must not overlap source mcp-server directory: {dest_base}")
    if src_resolved.is_relative_to(dest_base):
        raise McpGenError(f"destination must not contain source mcp-server directory: {dest_base}")

    selected_set: set[str] | None = None
    if selected_names is not None:
        selected_set = set()
        for raw_name in selected_names:
            name = raw_name.strip()
            if not name or "/" in name or "\\" in name or name in {".", ".."}:
                raise McpGenError(f"invalid MCP server name: {raw_name!r}")
            selected_set.add(name)

    available_map = {b.name: b for b in available}
    if selected_set is not None:
        missing = sorted(selected_set - set(available_map))
        if missing:
            raise McpGenError(f"MCP server(s) not found under {source}: {', '.join(missing)}")
        chosen = [available_map[name] for name in sorted(selected_set)]
    else:
        chosen = available

    actions: list[tuple[str, Path, bytes]] = []
    checked_directories = {output_root}

    for bundle in chosen:
        for path in bundle_files(bundle):
            content = path.read_bytes()
            relative = target_dir / path.relative_to(source)
            for parent in reversed(relative.parents):
                directory = output_root / parent
                if directory in checked_directories:
                    continue
                status = path_status(directory)
                if status is not None and not stat.S_ISDIR(status.st_mode):
                    raise McpGenError(f"expected a destination directory: {directory}")
                checked_directories.add(directory)
            destination = output_root / relative
            status = path_status(destination)
            if status is None:
                actions.append(("CREATE", relative, content))
            elif not stat.S_ISREG(status.st_mode):
                raise McpGenError(f"expected a regular destination file: {destination}")
            elif destination.read_bytes() != content:
                actions.append(("UPDATE", relative, content))

    copilot_cli_entries: dict[str, dict[str, object]] = {}
    vscode_entries: dict[str, dict[str, object]] = {}
    antigravity_entries: dict[str, dict[str, object]] = {}
    for bundle in chosen:
        server_args = build_server_args(bundle, target_dir)
        copilot_cli_entries[bundle.name] = {
            "type": "stdio",
            "command": "uv",
            "args": server_args,
            "tools": ["*"],
        }
        vscode_entries[bundle.name] = {
            "type": "stdio",
            "command": "uv",
            "args": server_args,
        }
        antigravity_entries[bundle.name] = {
            "command": "uv",
            "args": server_args,
        }

    for cfg_path, top_key, entries in (
        (COPILOT_CLI_CONFIG_PATH, "mcpServers", copilot_cli_entries),
        (VSCODE_CONFIG_PATH, "servers", vscode_entries),
        (ANTIGRAVITY_CONFIG_PATH, "mcpServers", antigravity_entries),
    ):
        planned = plan_config_file(output_root, cfg_path, top_key, entries)
        if planned is not None:
            actions.append(planned)

    return actions, [b.name for b in chosen]


def write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tempname = tempfile.mkstemp(prefix=".mcp-gen-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        if os.name != "nt":
            os.chmod(tempname, 0o644)
        os.replace(tempname, path)
    finally:
        if os.path.exists(tempname):
            os.unlink(tempname)


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path.cwd(),
        help="Output project root (default: current working directory)",
    )
    parser.add_argument(
        "--target-dir",
        default=".mcp",
        help="Relative destination directory under output root (default: .mcp)",
    )
    parser.add_argument(
        "--mcp",
        action="append",
        default=[],
        metavar="NAME",
        help="Copy only the specified MCP server directory under mcp-server/<NAME> (repeatable)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available MCP server bundles under mcp-server/ and exit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview actions without modifying files",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Return nonzero when destination files are out of date; do not modify files",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    if args.dry_run and args.check:
        parser.error("--dry-run and --check are mutually exclusive")

    source_root = Path(__file__).resolve().parents[2]
    output_root = args.output.resolve()

    try:
        if args.list:
            bundles = discover_bundles(source_root / "mcp-server")
            for bundle in bundles:
                print(bundle.name)
            return 0

        target_dir = validate_target_dir(args.target_dir)
        selected = tuple(args.mcp) if args.mcp else None
        actions, chosen_names = plan_mcp_copies(
            source_root,
            output_root,
            target_dir=target_dir,
            selected_names=selected,
        )

        seen_paths: set[Path] = set()
        for action, relative, _ in actions:
            if relative in seen_paths:
                raise McpGenError(f"conflicting output path planned multiple times: {relative}")
            seen_paths.add(relative)
            path = output_root / relative
            status = path_status(path)
            if action == "CREATE" and status is not None:
                raise McpGenError(f"refusing to replace existing path: {path}")

        for action, relative, _ in actions:
            print(f"{action:6} {output_root / relative}")
        if not actions:
            print("MCP servers are up to date.")

        if args.check:
            return 1 if actions else 0
        if args.dry_run:
            return 0

        for _, relative, content in actions:
            write_atomic(output_root / relative, content)

        if args.verbose:
            print(
                f"Source: {source_root / 'mcp-server'}; output: {output_root / target_dir}; "
                f"servers: {', '.join(chosen_names)}"
            )
        return 0
    except (McpGenError, OSError, UnicodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
