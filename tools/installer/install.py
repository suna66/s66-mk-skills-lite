#!/usr/bin/env python3
"""Interactive installer/updater for s66-mk-skills-lite (Skills, Rules, MCP, Hooks).

Supports Windows, Linux, and macOS via `uv` with zero third-party dependencies.
Reuses `tools/rule-gen/generate-rules.py`, `tools/mcp-gen/generate-mcp.py`,
and `tools/hook-gen/generate-hooks.py`.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import stat
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

SCOPES = ("project", "global")
TARGETS = ("copilot", "antigravity", "claude")
TARGET_LABELS = {
    "copilot": "GitHub Copilot",
    "antigravity": "Google Antigravity",
    "claude": "Claude Code",
}
COMPONENTS = ("rules", "skills", "mcp", "hooks")
COMPONENT_LABELS = {
    "rules": "Rules",
    "skills": "Skills",
    "mcp": "MCP servers",
    "hooks": "Hooks (opt-in guardrails)",
}


class InstallerError(Exception):
    pass


class InstallerCancelled(Exception):
    pass


def _load_tool_module(name: str, path: Path) -> ModuleType:
    if not path.is_file():
        raise InstallerError(f"Required tool module not found: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise InstallerError(f"Failed to load tool module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_generators(repo_root: Path) -> tuple[ModuleType, ModuleType]:
    rule_gen = _load_tool_module(
        "s66_rule_gen",
        repo_root / "tools" / "rule-gen" / "generate-rules.py",
    )
    mcp_gen = _load_tool_module(
        "s66_mcp_gen",
        repo_root / "tools" / "mcp-gen" / "generate-mcp.py",
    )
    return rule_gen, mcp_gen


def _load_hook_generator(repo_root: Path) -> ModuleType:
    return _load_tool_module(
        "s66_hook_gen",
        repo_root / "tools" / "hook-gen" / "generate-hooks.py",
    )


def _check_not_link(path: Path) -> os.stat_result | None:
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode) or (
        getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise InstallerError(f"refusing linked path: {path}")
    return st


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tempname = tempfile.mkstemp(prefix=".mk-install-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.replace(tempname, path)
    finally:
        if os.path.exists(tempname):
            os.unlink(tempname)


def _skill_base(scope: str, target: str, project_root: Path, home: Path) -> Path:
    if scope == "project":
        mapping = {
            "copilot": project_root / ".github" / "skills",
            "antigravity": project_root / ".agents" / "skills",
            "claude": project_root / ".claude" / "skills",
        }
    else:
        mapping = {
            "copilot": home / ".copilot" / "skills",
            "antigravity": home / ".gemini" / "antigravity" / "skills",
            "claude": home / ".claude" / "skills",
        }
    return mapping[target]


def _rule_root_map(scope: str, target: str, project_root: Path, home: Path) -> tuple[Path, Path]:
    """Return (rule_gen_prefix, destination_base) for mapping generate-rules output."""
    if scope == "project":
        mapping = {
            "copilot": (Path(".github"), project_root / ".github"),
            "antigravity": (Path(".agents/rules"), project_root / ".agents" / "rules"),
            "claude": (Path(".claude/rules"), project_root / ".claude" / "rules"),
        }
    else:
        mapping = {
            "copilot": (Path(".github"), home / ".copilot"),
            "antigravity": (Path(".agents/rules"), home / ".gemini" / "antigravity" / "rules"),
            "claude": (Path(".claude/rules"), home / ".claude" / "rules"),
        }
    return mapping[target]


def _mcp_target_and_config(
    scope: str, target: str, project_root: Path, home: Path
) -> tuple[Path, Path, str, bool]:
    """Return (bundle_base_dir, config_file_path, top_key, include_type_field)."""
    if scope == "project":
        shared = project_root / ".mcp"
        mapping = {
            "copilot": (shared, project_root / ".github" / "mcp.json", "mcpServers", True),
            "antigravity": (shared, project_root / ".agents" / "mcp_config.json", "mcpServers", False),
            "claude": (shared, project_root / ".mcp.json", "mcpServers", True),
        }
    else:
        mapping = {
            "copilot": (home / ".copilot" / "mcp", home / ".copilot" / "mcp_config.json", "mcpServers", True),
            "antigravity": (
                home / ".gemini" / "antigravity" / "mcp",
                home / ".gemini" / "antigravity" / "mcp_config.json",
                "mcpServers",
                False,
            ),
            "claude": (home / ".claude" / "mcp", home / ".claude" / "mcp.json", "mcpServers", True),
        }
    return mapping[target]


def _plan_rules(
    rule_gen: ModuleType,
    repo_root: Path,
    scope: str,
    targets: list[str],
    project_root: Path,
    home: Path,
) -> list[tuple[str, Path, bytes | None]]:
    all_rules: dict[Path, str] = rule_gen.generate(repo_root, with_claude=("claude" in targets))
    actions: list[tuple[str, Path, bytes | None]] = []

    for target in targets:
        prefix, dest_base = _rule_root_map(scope, target, project_root, home)
        desired: dict[Path, str] = {}
        for rel_path, content in all_rules.items():
            try:
                sub = rel_path.relative_to(prefix)
            except ValueError:
                continue
            desired[dest_base / sub] = content

        existing: dict[Path, str] = {}
        if target == "copilot":
            candidates = [dest_base / "copilot-instructions.md"]
            inst_dir = dest_base / "instructions"
            if inst_dir.is_dir():
                candidates.extend(inst_dir.glob("*.instructions.md"))
        else:
            candidates = list(dest_base.glob("*.md")) if dest_base.is_dir() else []

        for path in candidates:
            st = _check_not_link(path)
            if st is not None and stat.S_ISREG(st.st_mode):
                existing[path] = path.read_text(encoding="utf-8-sig")

        for dest, content in sorted(desired.items()):
            st = _check_not_link(dest)
            if st is not None and not stat.S_ISREG(st.st_mode):
                raise InstallerError(f"expected a regular rule file: {dest}")
            if dest in existing:
                if existing[dest] != content:
                    actions.append(("UPDATE", dest, content.encode("utf-8")))
            else:
                actions.append(("CREATE", dest, content.encode("utf-8")))

        for dest, content in sorted(existing.items()):
            if dest not in desired and rule_gen.is_managed_rule(content):
                actions.append(("DELETE", dest, None))

    return actions


def _discover_skill_bundles(source_dir: Path) -> list[str]:
    if not source_dir.is_dir():
        return []
    names: list[str] = []
    for entry in sorted(source_dir.iterdir()):
        st = _check_not_link(entry)
        if st is None or not stat.S_ISDIR(st.st_mode):
            continue
        manifest = _check_not_link(entry / "SKILL.md")
        if manifest is not None and stat.S_ISREG(manifest.st_mode):
            names.append(entry.name)
    return names


def _plan_skills(
    rule_gen: ModuleType,
    repo_root: Path,
    scope: str,
    targets: list[str],
    project_root: Path,
    home: Path,
    *,
    include_all_optional: bool,
    optional_names: list[str],
) -> list[tuple[str, Path, bytes | None]]:
    sources: list[tuple[Path, set[str] | None]] = [(repo_root / "skills", None)]
    opt_dir = repo_root / "optional-skills"
    if include_all_optional:
        sources.append((opt_dir, None))
    elif optional_names:
        for name in optional_names:
            if not name or "/" in name or "\\" in name or name in {".", ".."}:
                raise InstallerError(f"invalid optional skill name: {name!r}")
        sources.append((opt_dir, set(optional_names)))

    actions: list[tuple[str, Path, bytes | None]] = []
    for src_dir, selected in sources:
        st = _check_not_link(src_dir)
        if st is None or not stat.S_ISDIR(st.st_mode):
            raise InstallerError(f"skills directory not found: {src_dir}")
        found: set[str] = set()
        for bundle in sorted(src_dir.iterdir()):
            b_st = _check_not_link(bundle)
            if b_st is None or not stat.S_ISDIR(b_st.st_mode):
                continue
            if selected is not None and bundle.name not in selected:
                continue
            manifest = _check_not_link(bundle / "SKILL.md")
            if manifest is None or not stat.S_ISREG(manifest.st_mode):
                continue
            found.add(bundle.name)
            is_optional = src_dir == opt_dir
            for src_file in rule_gen.skill_files(bundle):
                raw_content = src_file.read_bytes()
                is_manifest = src_file.parent == bundle and src_file.name == "SKILL.md"
                rel = src_file.relative_to(src_dir)
                for target in targets:
                    dest_base = _skill_base(scope, target, project_root, home)
                    if is_manifest:
                        if scope == "project":
                            scripts_prefix = (
                                dest_base.relative_to(project_root) / "_shared" / "scripts"
                            ).as_posix()
                        else:
                            scripts_prefix = (dest_base / "_shared" / "scripts").as_posix()
                        content = rule_gen.render_skill_manifest(
                            raw_content,
                            skill_name=bundle.name,
                            target=target,
                            shared_scripts_prefix=scripts_prefix,
                            is_optional=is_optional,
                        )
                    else:
                        content = raw_content
                    dest = dest_base / rel
                    _check_not_link(dest_base)
                    d_st = _check_not_link(dest)
                    if d_st is None:
                        actions.append(("CREATE", dest, content))
                    elif not stat.S_ISREG(d_st.st_mode):
                        raise InstallerError(f"expected a regular skill file: {dest}")
                    elif dest.read_bytes() != content:
                        actions.append(("UPDATE", dest, content))
        if selected is not None:
            missing = sorted(selected - found)
            if missing:
                raise InstallerError(
                    f"optional skill(s) not found under {src_dir}: {', '.join(missing)}"
                )
        elif not found:
            raise InstallerError(f"no skill bundles found under {src_dir}")

    scripts_dir = repo_root / "scripts"
    scripts_st = _check_not_link(scripts_dir)
    if scripts_st is not None:
        if not stat.S_ISDIR(scripts_st.st_mode):
            raise InstallerError(f"expected scripts directory: {scripts_dir}")
        for src_file in rule_gen.shared_script_files(scripts_dir):
            content = src_file.read_bytes()
            rel = src_file.relative_to(scripts_dir)
            for target in targets:
                dest_base = _skill_base(scope, target, project_root, home)
                _check_not_link(dest_base)
                dest = dest_base / "_shared" / "scripts" / rel
                for parent in reversed(dest.relative_to(dest_base).parents):
                    if parent == Path("."):
                        continue
                    p_st = _check_not_link(dest_base / parent)
                    if p_st is not None and not stat.S_ISDIR(p_st.st_mode):
                        raise InstallerError(
                            f"expected a shared script destination directory: {dest_base / parent}"
                        )
                d_st = _check_not_link(dest)
                if d_st is None:
                    actions.append(("CREATE", dest, content))
                elif not stat.S_ISREG(d_st.st_mode):
                    raise InstallerError(f"expected a regular shared script file: {dest}")
                elif dest.read_bytes() != content:
                    actions.append(("UPDATE", dest, content))

    return actions


def _plan_mcp(
    mcp_gen: ModuleType,
    repo_root: Path,
    scope: str,
    targets: list[str],
    project_root: Path,
    home: Path,
    *,
    selected_mcps: list[str] | None,
) -> list[tuple[str, Path, bytes | None]]:
    source_dir = repo_root / "mcp-server"
    available = mcp_gen.discover_bundles(source_dir)
    if not available:
        raise InstallerError(f"no MCP server bundles found under {source_dir}")
    available_map = {b.name: b for b in available}

    if selected_mcps is not None:
        if not selected_mcps:
            return []
        for name in selected_mcps:
            if name not in available_map:
                raise InstallerError(f"MCP server not found under {source_dir}: {name}")
        chosen = [available_map[name] for name in sorted(set(selected_mcps))]
    else:
        chosen = available

    src_resolved = source_dir.resolve()
    actions: list[tuple[str, Path, bytes | None]] = []
    copied_bases: set[Path] = set()

    for target in targets:
        bundle_base, config_path, top_key, include_type = _mcp_target_and_config(
            scope, target, project_root, home
        )
        base_resolved = bundle_base.resolve()
        if base_resolved == src_resolved or base_resolved.is_relative_to(src_resolved):
            raise InstallerError(f"MCP destination overlaps source directory: {bundle_base}")
        if src_resolved.is_relative_to(base_resolved):
            raise InstallerError(f"MCP destination contains source directory: {bundle_base}")

        if base_resolved not in copied_bases:
            copied_bases.add(base_resolved)
            for bundle in chosen:
                for src_file in mcp_gen.bundle_files(bundle):
                    content = src_file.read_bytes()
                    dest = bundle_base / src_file.relative_to(source_dir)
                    d_st = _check_not_link(dest)
                    if d_st is None:
                        actions.append(("CREATE", dest, content))
                    elif not stat.S_ISREG(d_st.st_mode):
                        raise InstallerError(f"expected a regular MCP file: {dest}")
                    elif dest.read_bytes() != content:
                        actions.append(("UPDATE", dest, content))

        entries: dict[str, dict[str, object]] = {}
        arg_base = bundle_base.relative_to(project_root) if scope == "project" else bundle_base.resolve()
        for bundle in chosen:
            server_args = mcp_gen.build_server_args(bundle, arg_base)
            entry: dict[str, object] = {"command": "uv", "args": server_args}
            if include_type:
                entry = {"type": "stdio", **entry}
            entries[bundle.name] = entry

        planned_cfg = mcp_gen.plan_config_file(
            config_path.parent,
            Path(config_path.name),
            top_key,
            entries,
        )
        if planned_cfg is not None:
            action, rel_name, content = planned_cfg
            actions.append((action, config_path.parent / rel_name, content))

    return actions


def _plan_hooks(
    hook_gen: ModuleType,
    repo_root: Path,
    scope: str,
    targets: list[str],
    project_root: Path,
    home: Path,
) -> list[tuple[str, Path, bytes | None]]:
    try:
        planned = hook_gen.plan_hooks(repo_root, scope, targets, project_root, home)
    except Exception as exc:  # HookGenError or filesystem errors
        raise InstallerError(str(exc)) from exc
    return [(action, path, content) for action, path, content in planned]


def _deduplicate_actions(
    actions: list[tuple[str, Path, bytes | None]],
) -> list[tuple[str, Path, bytes | None]]:
    seen: dict[Path, tuple[str, bytes | None]] = {}
    ordered: list[tuple[str, Path, bytes | None]] = []
    for action, path, content in actions:
        resolved = path.resolve()
        if resolved in seen:
            prev_action, prev_content = seen[resolved]
            if prev_action != action or prev_content != content:
                raise InstallerError(f"conflicting actions planned for: {path}")
            continue
        seen[resolved] = (action, content)
        ordered.append((action, path, content))
    return ordered


def _prompt_single(title: str, options: list[tuple[str, str]], default_index: int = 1) -> str:
    print(f"\n{title}")
    for idx, (_, label) in enumerate(options, start=1):
        suffix = " (default)" if idx == default_index else ""
        print(f"  {idx}) {label}{suffix}")
    while True:
        raw = input(f"Select [1-{len(options)}] (default {default_index}): ").strip()
        if not raw:
            return options[default_index - 1][0]
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(options):
                return options[num - 1][0]
        for key, _ in options:
            if raw.lower() == key.lower():
                return key
        print("Invalid selection. Try again.")


def _prompt_multi(title: str, options: list[tuple[str, str]], *, allow_empty: bool = False) -> list[str]:
    print(f"\n{title}")
    for idx, (_, label) in enumerate(options, start=1):
        print(f"  {idx}) {label}")
    print("  a) All")
    while True:
        raw = input("Select comma-separated numbers or 'a' (default: a): ").strip()
        if not raw or raw.lower() in {"a", "all"}:
            return [k for k, _ in options]
        if raw.lower() in {"none", "n"} and allow_empty:
            return []
        chosen: list[str] = []
        valid = True
        for part in raw.split(","):
            token = part.strip()
            if token.isdigit():
                num = int(token)
                if 1 <= num <= len(options):
                    key = options[num - 1][0]
                    if key not in chosen:
                        chosen.append(key)
                    continue
            matched = next((k for k, _ in options if k.lower() == token.lower()), None)
            if matched is not None:
                if matched not in chosen:
                    chosen.append(matched)
                continue
            valid = False
            break
        if valid and (chosen or allow_empty):
            return chosen
        print("Invalid selection. Enter comma-separated numbers (e.g. 1,3) or 'a'.")


def _parse_csv_choices(raw_list: list[str] | None, allowed: tuple[str, ...], flag: str) -> list[str]:
    if not raw_list:
        return []
    result: list[str] = []
    for item in raw_list:
        for token in item.split(","):
            key = token.strip().lower()
            if key == "all":
                return list(allowed)
            if key not in allowed:
                raise InstallerError(f"invalid {flag} value: {token!r} (expected: {', '.join(allowed)})")
            if key not in result:
                result.append(key)
    return result


def _read_checkbox_key() -> str:
    """Read a single logical navigation/toggle key from the terminal."""
    if os.name == "nt":
        import msvcrt

        ch = msvcrt.getwch()
        if ch in {"\x00", "\xe0"}:
            ext = msvcrt.getwch()
            if ext == "H":
                return "UP"
            if ext == "P":
                return "DOWN"
            return "OTHER"
        if ch in {"\r", "\n"}:
            return "ENTER"
        if ch == " ":
            return "SPACE"
        if ch in {"a", "A"}:
            return "TOGGLE_ALL"
        if ch in {"k", "K"}:
            return "UP"
        if ch in {"j", "J"}:
            return "DOWN"
        if ch == "\x1b":
            return "CANCEL"
        if ch == "\x03":
            raise KeyboardInterrupt
        return "OTHER"

    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        ch = os.read(fd, 1).decode("utf-8", errors="ignore")
        if ch == "\x1b":
            ready, _, _ = select.select([fd], [], [], 0.05)
            if ready:
                seq = os.read(fd, 2).decode("utf-8", errors="ignore")
                if seq == "[A":
                    return "UP"
                if seq == "[B":
                    return "DOWN"
                return "OTHER"
            return "CANCEL"
        if ch in {"\r", "\n"}:
            return "ENTER"
        if ch == " ":
            return "SPACE"
        if ch in {"a", "A"}:
            return "TOGGLE_ALL"
        if ch in {"k", "K"}:
            return "UP"
        if ch in {"j", "J"}:
            return "DOWN"
        if ch == "\x03":
            raise KeyboardInterrupt
        return "OTHER"
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def _enable_windows_ansi() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_vt = 0x0004
        if not (mode.value & enable_vt):
            if not kernel32.SetConsoleMode(handle, mode.value | enable_vt):
                return False
        return True
    except (AttributeError, OSError):
        return False


def _apply_checkbox_key(
    key: str,
    cursor: int,
    selected: set[int],
    count: int,
) -> tuple[int, set[int], bool]:
    """Pure state transition for checkbox navigation/selection."""
    if count <= 0:
        return 0, set(), True
    if key == "UP":
        return (cursor - 1) % count, selected, False
    if key == "DOWN":
        return (cursor + 1) % count, selected, False
    if key == "SPACE":
        updated = set(selected)
        if cursor in updated:
            updated.remove(cursor)
        else:
            updated.add(cursor)
        return cursor, updated, False
    if key == "TOGGLE_ALL":
        if len(selected) == count:
            return cursor, set(), False
        return cursor, set(range(count)), False
    if key == "ENTER":
        return cursor, selected, True
    return cursor, selected, False


def _truncate_line(text: str, max_cols: int) -> str:
    if max_cols <= 4 or len(text) <= max_cols:
        return text
    return text[: max_cols - 1] + "…"


def _prompt_checkbox(
    title: str,
    options: list[tuple[str, str]],
    *,
    default_selected: bool = False,
    default_selected_keys: set[str] | None = None,
    allow_empty: bool = True,
    empty_label: str = "none",
    key_reader: Callable[[], str] | None = None,
) -> list[str]:
    if not options:
        return []

    interactive_tty = key_reader is not None or (
        sys.stdin.isatty() and sys.stdout.isatty() and _enable_windows_ansi()
    )
    if not interactive_tty:
        return _prompt_multi(title, options, allow_empty=allow_empty)

    reader = key_reader or _read_checkbox_key
    cursor = 0
    if default_selected_keys is not None:
        selected: set[int] = {
            idx for idx, (key, _) in enumerate(options) if key in default_selected_keys
        }
    else:
        selected = set(range(len(options))) if default_selected else set()
    notice = ""

    print(f"\n{title}")
    print("  (↑/↓ or j/k: move, Space: toggle, a: toggle all, Enter: confirm, Esc: cancel)")

    rendered_lines = 0
    while True:
        cols = max(20, shutil.get_terminal_size((80, 24)).columns - 1)
        lines: list[str] = []
        for idx, (_, label) in enumerate(options):
            pointer = ">" if idx == cursor else " "
            mark = "x" if idx in selected else " "
            lines.append(_truncate_line(f"  {pointer} [{mark}] {label}", cols))
        status_text = notice or f"  Selected: {len(selected)}/{len(options)}"
        lines.append(_truncate_line(status_text, cols))

        if rendered_lines:
            sys.stdout.write(f"\x1b[{rendered_lines}A")
        for ln in lines:
            sys.stdout.write(f"\r\x1b[2K{ln}\n")
        sys.stdout.flush()
        rendered_lines = len(lines)

        key = reader()
        if key == "CANCEL":
            sys.stdout.write("\x1b[1A\r\x1b[2K  Cancelled.\n")
            sys.stdout.flush()
            raise InstallerCancelled
        notice = ""
        cursor, selected, done = _apply_checkbox_key(key, cursor, selected, len(options))
        if done:
            if not selected and not allow_empty:
                notice = "  Select at least one item before pressing Enter."
                continue
            chosen = [options[i][0] for i in range(len(options)) if i in selected]
            summary = ", ".join(chosen) if chosen else empty_label
            sys.stdout.write(f"\x1b[1A\r\x1b[2K  Selected: {summary}\n")
            sys.stdout.flush()
            return chosen


def _interactive_wizard(repo_root: Path, mcp_gen: ModuleType) -> dict[str, object]:
    print("s66-mk-skills-lite Installer / Updater")
    scope = _prompt_single(
        "1. Install scope:",
        [("project", "Project (current or specified repository)"), ("global", "Global (user home directory)")],
        default_index=1,
    )
    if scope == "project":
        default_dir = str(Path.cwd())
        raw_out = input(f"\nProject root path (default: {default_dir}): ").strip()
        output_root = Path(raw_out).expanduser().resolve() if raw_out else Path.cwd().resolve()
    else:
        output_root = Path.home().resolve()

    targets = _prompt_checkbox(
        "2. Target agent(s):",
        [(k, TARGET_LABELS[k]) for k in TARGETS],
        default_selected=True,
        allow_empty=False,
    )
    components = _prompt_checkbox(
        "3. Components to install/update:",
        [(k, COMPONENT_LABELS[k]) for k in COMPONENTS],
        default_selected=True,
        default_selected_keys={"rules", "skills", "mcp"},
        allow_empty=False,
    )

    include_all_optional = False
    optional_names: list[str] = []
    if "skills" in components:
        available_opt = _discover_skill_bundles(repo_root / "optional-skills")
        if available_opt:
            optional_names = _prompt_checkbox(
                "4. Optional skills to include (core skills/ are always installed; press Enter for core only):",
                [(name, name) for name in available_opt],
                default_selected=False,
                allow_empty=True,
                empty_label="none (core skills only)",
            )

    selected_mcps: list[str] | None = None
    if "mcp" in components:
        bundles = [b.name for b in mcp_gen.discover_bundles(repo_root / "mcp-server")]
        if bundles:
            selected_mcps = _prompt_checkbox(
                "5. MCP servers to install/update:",
                [(name, name) for name in bundles],
                default_selected=True,
                allow_empty=True,
                empty_label="none (MCP skipped)",
            )

    return {
        "scope": scope,
        "output_root": output_root,
        "targets": targets,
        "components": components,
        "include_all_optional": include_all_optional,
        "optional_names": optional_names,
        "selected_mcps": selected_mcps,
    }


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=SCOPES, help="Install scope: project or global")
    parser.add_argument(
        "-o", "--output", type=Path, default=None, help="Project root path (for --scope project)"
    )
    parser.add_argument(
        "--target",
        action="append",
        help="Target agent(s): copilot, antigravity, claude, or all (repeatable/comma-separated)",
    )
    parser.add_argument(
        "--component",
        action="append",
        help="Component(s): rules, skills, mcp, hooks, or all (repeatable/comma-separated)",
    )
    parser.add_argument(
        "--skills-mode",
        choices=("core", "all"),
        default="core",
        help="Skills bundle selection when installing skills (default: core)",
    )
    parser.add_argument(
        "--optional-skill",
        action="append",
        default=[],
        metavar="NAME",
        help="Include specific optional skill(s) (repeatable)",
    )
    parser.add_argument(
        "--mcp",
        action="append",
        default=[],
        metavar="NAME",
        help="Install specific MCP server(s) only (repeatable)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying files")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if updates are needed, 0 if up to date, 2 on error",
    )
    parser.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    if args.dry_run and args.check:
        parser.error("--dry-run and --check are mutually exclusive")

    repo_root = Path(__file__).resolve().parents[2]
    home = Path.home().resolve()

    try:
        rule_gen, mcp_gen = _load_generators(repo_root)
        non_interactive = bool(args.scope or args.target or args.component)

        if non_interactive:
            if not args.scope or not args.target or not args.component:
                raise InstallerError(
                    "In non-interactive mode, --scope, --target, and --component are all required."
                )
            scope = args.scope
            output_root = (args.output or Path.cwd()).expanduser().resolve()
            targets = _parse_csv_choices(args.target, TARGETS, "--target")
            components = _parse_csv_choices(args.component, COMPONENTS, "--component")
            include_all_optional = args.skills_mode == "all"
            optional_names = list(args.optional_skill)
            selected_mcps = list(args.mcp) if args.mcp else None
        else:
            if not sys.stdin.isatty():
                raise InstallerError(
                    "Non-interactive stdin detected. Specify --scope, --target, and --component."
                )
            answers = _interactive_wizard(repo_root, mcp_gen)
            scope = str(answers["scope"])
            output_root = answers["output_root"]
            assert isinstance(output_root, Path)
            targets = answers["targets"]
            assert isinstance(targets, list)
            components = answers["components"]
            assert isinstance(components, list)
            include_all_optional = bool(answers["include_all_optional"])
            optional_names = answers["optional_names"]
            assert isinstance(optional_names, list)
            selected_mcps = answers["selected_mcps"]
            assert selected_mcps is None or isinstance(selected_mcps, list)

        actions: list[tuple[str, Path, bytes | None]] = []
        if "rules" in components:
            actions.extend(_plan_rules(rule_gen, repo_root, scope, targets, output_root, home))
        if "skills" in components:
            actions.extend(
                _plan_skills(
                    rule_gen,
                    repo_root,
                    scope,
                    targets,
                    output_root,
                    home,
                    include_all_optional=include_all_optional,
                    optional_names=optional_names,
                )
            )
        if "mcp" in components:
            actions.extend(
                _plan_mcp(
                    mcp_gen,
                    repo_root,
                    scope,
                    targets,
                    output_root,
                    home,
                    selected_mcps=selected_mcps,
                )
            )
        if "hooks" in components:
            hook_gen = _load_hook_generator(repo_root)
            actions.extend(
                _plan_hooks(hook_gen, repo_root, scope, targets, output_root, home)
            )

        actions = _deduplicate_actions(actions)

        counts = {"CREATE": 0, "UPDATE": 0, "DELETE": 0}
        for action, path, _ in actions:
            counts[action] += 1
            print(f"{action:6} {path}")

        if not actions:
            print("Everything selected is already up to date.")
            return 0

        print(
            f"\nSummary: {counts['CREATE']} create, {counts['UPDATE']} update, {counts['DELETE']} delete "
            f"(scope={scope}, targets={','.join(targets)}, components={','.join(components)})"
        )

        if args.check:
            return 1
        if args.dry_run:
            return 0

        if not non_interactive and not args.yes:
            confirm = input("Proceed? [Y/n]: ").strip().lower()
            if confirm in {"n", "no"}:
                print("Cancelled.")
                return 0

        for action, path, content in actions:
            if action == "DELETE":
                path.unlink()
            else:
                assert content is not None
                _atomic_write(path, content)

        if args.verbose:
            print(f"Completed: {len(actions)} change(s) applied.")
        return 0
    except InstallerCancelled:
        return 0
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 0
    except (InstallerError, OSError, UnicodeError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
