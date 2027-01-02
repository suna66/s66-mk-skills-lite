#!/usr/bin/env python3
"""Unit tests for tools/hook-gen/generate-hooks.py."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOK_GEN_PATH = REPO_ROOT / "tools" / "hook-gen" / "generate-hooks.py"


def _load_hook_gen():
    spec = importlib.util.spec_from_file_location("s66_hook_gen_under_test", HOOK_GEN_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["s66_hook_gen_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


hook_gen = _load_hook_gen()


class GenerateHooksTests(unittest.TestCase):
    def test_project_install_dry_run_check_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            project.mkdir()

            # Dry-run creates nothing
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = hook_gen.run(["-o", str(project), "--dry-run"])
            self.assertEqual(rc, 0)
            self.assertFalse((project / ".github").exists())
            self.assertFalse((project / ".agents").exists())
            self.assertFalse((project / ".claude").exists())

            # --check returns 1 before install
            with redirect_stdout(io.StringIO()):
                self.assertEqual(hook_gen.run(["-o", str(project), "--check"]), 1)

            # Actual install creates scripts & configs for all 3 targets
            with redirect_stdout(io.StringIO()):
                self.assertEqual(hook_gen.run(["-o", str(project)]), 0)

            self.assertTrue((project / ".github/hooks/scripts/mk_hook.py").is_file())
            self.assertTrue((project / ".github/hooks/mk-hooks.json").is_file())
            self.assertTrue((project / ".agents/hooks/mk_hook.py").is_file())
            self.assertTrue((project / ".agents/hooks.json").is_file())
            self.assertTrue((project / ".claude/hooks/mk_hook.py").is_file())
            self.assertTrue((project / ".claude/settings.json").is_file())

            # --check returns 0 after install
            with redirect_stdout(io.StringIO()):
                self.assertEqual(hook_gen.run(["-o", str(project), "--check"]), 0)

    def test_safe_merge_preserves_existing_antigravity_and_claude_configs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / ".agents").mkdir(parents=True)
            (project / ".claude").mkdir(parents=True)

            # Existing Antigravity hooks.json with a custom hook
            ag_cfg = project / ".agents" / "hooks.json"
            ag_cfg.write_text(
                json.dumps({"my-lint": {"PostToolUse": []}}, indent=2) + "\n",
                encoding="utf-8",
            )

            # Existing Claude settings.json with unrelated keys + custom hook
            cl_cfg = project / ".claude" / "settings.json"
            cl_cfg.write_text(
                json.dumps(
                    {
                        "permissions": {"allow": ["Read"]},
                        "hooks": {
                            "Stop": [{"hooks": [{"type": "command", "command": "echo done"}]}],
                            "PreToolUse": [
                                {
                                    "matcher": "Bash",
                                    "hooks": [{"type": "command", "command": "./custom.sh"}],
                                }
                            ],
                        },
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

            with redirect_stdout(io.StringIO()):
                self.assertEqual(hook_gen.run(["-o", str(project), "--target", "antigravity,claude"]), 0)

            ag_loaded = json.loads(ag_cfg.read_text(encoding="utf-8"))
            self.assertIn("my-lint", ag_loaded)
            self.assertIn("mk-devteam-guard", ag_loaded)
            self.assertIn("PreToolUse", ag_loaded["mk-devteam-guard"])
            self.assertIn("PostToolUse", ag_loaded["mk-devteam-guard"])

            cl_loaded = json.loads(cl_cfg.read_text(encoding="utf-8"))
            self.assertEqual(cl_loaded["permissions"], {"allow": ["Read"]})
            self.assertIn("Stop", cl_loaded["hooks"])
            pre_entries = cl_loaded["hooks"]["PreToolUse"]
            self.assertEqual(len(pre_entries), 2)
            self.assertEqual(pre_entries[0]["hooks"][0]["command"], "./custom.sh")
            self.assertIn("mk_hook.py --agent claude", pre_entries[1]["hooks"][0]["command"])
            post_entries = cl_loaded["hooks"]["PostToolUse"]
            self.assertEqual(len(post_entries), 1)
            self.assertIn("--event post-tool-use", post_entries[0]["hooks"][0]["command"])

            # Re-running does not duplicate Claude managed entry
            with redirect_stdout(io.StringIO()):
                self.assertEqual(hook_gen.run(["-o", str(project), "--target", "claude", "--check"]), 0)

    def test_global_scope_destinations_match_agent_conventions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            actions = hook_gen.plan_hooks(
                REPO_ROOT,
                "global",
                ["copilot", "antigravity", "claude"],
                fake_home,
                fake_home,
            )
            paths = {p for _, p, _ in actions}
            self.assertIn(fake_home / ".copilot/hooks/mk-hooks.json", paths)
            self.assertIn(fake_home / ".copilot/hooks/scripts/mk_hook.py", paths)
            # Antigravity global hooks live under ~/.gemini/config/hooks.json
            self.assertIn(fake_home / ".gemini/config/hooks.json", paths)
            self.assertIn(fake_home / ".gemini/config/hooks/mk_hook.py", paths)
            self.assertIn(fake_home / ".claude/settings.json", paths)
            self.assertIn(fake_home / ".claude/hooks/mk_hook.py", paths)

    def test_refuses_symlink_destination(self) -> None:
        if os.name == "nt":
            self.skipTest("symlink creation may require elevated privileges on Windows")
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            other = Path(tmp) / "outside"
            project.mkdir()
            other.mkdir()
            (project / ".agents").symlink_to(other)

            with self.assertRaises(hook_gen.HookGenError):
                hook_gen.plan_hooks(REPO_ROOT, "project", ["antigravity"], project, Path.home())


if __name__ == "__main__":
    unittest.main()
