#!/usr/bin/env python3
"""Unit tests for checkbox selection and MCP empty-selection handling in tools/installer/install.py."""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
INSTALLER_PATH = REPO_ROOT / "tools" / "installer" / "install.py"


def _load_installer():
    spec = importlib.util.spec_from_file_location("s66_installer_under_test", INSTALLER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["s66_installer_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


installer = _load_installer()


class CheckboxSelectionTests(unittest.TestCase):
    def test_optional_skills_default_unchecked_enter_returns_empty(self) -> None:
        keys = iter(["ENTER"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            chosen = installer._prompt_checkbox(
                "Optional skills:",
                [("mk-audit", "mk-audit"), ("mk-auto", "mk-auto"), ("mk-docs", "mk-docs")],
                default_selected=False,
                allow_empty=True,
                empty_label="none (core skills only)",
                key_reader=lambda: next(keys),
            )
        self.assertEqual(chosen, [])
        self.assertIn("none (core skills only)", buf.getvalue())

    def test_checkbox_navigation_toggle_and_order(self) -> None:
        # Start cursor=0 -> DOWN (1) -> SPACE (select 1) -> DOWN (2) -> DOWN (wrap to 0) -> SPACE (select 0) -> ENTER
        keys = iter(["DOWN", "SPACE", "DOWN", "DOWN", "SPACE", "ENTER"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            chosen = installer._prompt_checkbox(
                "Optional skills:",
                [("mk-audit", "mk-audit"), ("mk-auto", "mk-auto"), ("mk-docs", "mk-docs")],
                default_selected=False,
                allow_empty=True,
                key_reader=lambda: next(keys),
            )
        # Returned in original option order regardless of toggle order
        self.assertEqual(chosen, ["mk-audit", "mk-auto"])

    def test_checkbox_toggle_all_from_default_checked_and_allow_empty(self) -> None:
        # Default all checked -> 'a' clears all -> ENTER returns []
        keys = iter(["TOGGLE_ALL", "ENTER"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            chosen = installer._prompt_checkbox(
                "MCP servers:",
                [("md-analysis", "md-analysis"), ("web-search", "web-search")],
                default_selected=True,
                allow_empty=True,
                empty_label="none (MCP skipped)",
                key_reader=lambda: next(keys),
            )
        self.assertEqual(chosen, [])
        self.assertIn("none (MCP skipped)", buf.getvalue())

    def test_checkbox_disallows_empty_when_required(self) -> None:
        # Try ENTER with nothing selected -> rejected -> TOGGLE_ALL -> ENTER
        keys = iter(["ENTER", "TOGGLE_ALL", "ENTER"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            chosen = installer._prompt_checkbox(
                "Required:",
                [("a", "A"), ("b", "B")],
                default_selected=False,
                allow_empty=False,
                key_reader=lambda: next(keys),
            )
        self.assertEqual(chosen, ["a", "b"])
        self.assertIn("Select at least one item", buf.getvalue())

    def test_plan_mcp_empty_list_skips_while_none_selects_all(self) -> None:
        _, mcp_gen = installer._load_generators(REPO_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            skipped = installer._plan_mcp(
                mcp_gen,
                REPO_ROOT,
                "project",
                ["antigravity"],
                out,
                Path.home(),
                selected_mcps=[],
            )
            self.assertEqual(skipped, [])

            all_mcps = installer._plan_mcp(
                mcp_gen,
                REPO_ROOT,
                "project",
                ["antigravity"],
                out,
                Path.home(),
                selected_mcps=None,
            )
            self.assertGreater(len(all_mcps), 0)

    def test_esc_cancels_installation_cleanly(self) -> None:
        keys = iter(["DOWN", "CANCEL"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(installer.InstallerCancelled):
                installer._prompt_checkbox(
                    "Optional skills:",
                    [("mk-audit", "mk-audit"), ("mk-auto", "mk-auto")],
                    default_selected=False,
                    allow_empty=True,
                    key_reader=lambda: next(keys),
                )
        self.assertIn("Cancelled.", buf.getvalue())

        # run() handles InstallerCancelled cleanly with exit code 0 and zero file writes
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch.object(installer, "_interactive_wizard", side_effect=installer.InstallerCancelled),
        ):
            rc = installer.run([])
        self.assertEqual(rc, 0)

    def test_wizard_uses_checkbox_for_targets_components_optional_and_mcp(self) -> None:
        _, mcp_gen = installer._load_generators(REPO_ROOT)
        calls: list[tuple[str, bool, bool]] = []

        def fake_checkbox(title, options, *, default_selected=False, allow_empty=True, **kwargs):
            calls.append((title, default_selected, allow_empty))
            if "Components" in title:
                return ["skills", "mcp"]
            return [options[0][0]]

        with (
            mock.patch.object(installer, "_prompt_single", return_value="global"),
            mock.patch.object(installer, "_prompt_checkbox", side_effect=fake_checkbox),
        ):
            res = installer._interactive_wizard(REPO_ROOT, mcp_gen)

        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0][1:], (True, False))   # Target agent(s): default ON, required
        self.assertEqual(calls[1][1:], (True, False))   # Components: default ON, required
        self.assertEqual(calls[2][1:], (False, True))   # Optional skills: default OFF, allow empty
        self.assertEqual(calls[3][1:], (True, True))    # MCP servers: default ON, allow empty
        self.assertEqual(res["targets"], ["copilot"])

    def test_non_tty_falls_back_to_prompt_multi(self) -> None:
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=False),
            mock.patch.object(sys.stdout, "isatty", return_value=False),
            mock.patch.object(installer, "_prompt_multi", return_value=["mk-auto"]) as pm,
        ):
            chosen = installer._prompt_checkbox(
                "Optional skills:",
                [("mk-audit", "mk-audit"), ("mk-auto", "mk-auto")],
                default_selected=False,
                allow_empty=True,
            )
        self.assertEqual(chosen, ["mk-auto"])
        pm.assert_called_once()

    def test_components_checkbox_leaves_hooks_unchecked_by_default(self) -> None:
        keys = iter(["ENTER"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            chosen = installer._prompt_checkbox(
                "3. Components to install/update:",
                [(k, installer.COMPONENT_LABELS[k]) for k in installer.COMPONENTS],
                default_selected=True,
                default_selected_keys={"rules", "skills", "mcp"},
                allow_empty=False,
                key_reader=lambda: next(keys),
            )
        self.assertEqual(chosen, ["rules", "skills", "mcp"])
        self.assertNotIn("hooks", chosen)

    def test_non_interactive_component_hooks_installs_and_checks_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            with redirect_stdout(io.StringIO()):
                rc = installer.run([
                    "--scope", "project",
                    "-o", str(proj),
                    "--target", "copilot,antigravity,claude",
                    "--component", "hooks",
                ])
            self.assertEqual(rc, 0)
            self.assertTrue((proj / ".github/hooks/mk-hooks.json").is_file())
            self.assertTrue((proj / ".agents/hooks.json").is_file())
            self.assertTrue((proj / ".claude/settings.json").is_file())

            with redirect_stdout(io.StringIO()):
                rc_check = installer.run([
                    "--scope", "project",
                    "-o", str(proj),
                    "--target", "copilot,antigravity,claude",
                    "--component", "hooks",
                    "--check",
                ])
            self.assertEqual(rc_check, 0)


if __name__ == "__main__":
    unittest.main()
