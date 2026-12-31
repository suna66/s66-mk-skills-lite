"""Unit tests for tools/mcp-gen/generate-mcp.py."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest


def _load_generate_mcp():
    script = Path(__file__).resolve().parents[1] / "generate-mcp.py"
    spec = importlib.util.spec_from_file_location("generate_mcp_under_test", script)
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load generate-mcp.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MOD = _load_generate_mcp()


class GenerateMcpTests(unittest.TestCase):
    def test_validate_target_dir_rejects_unsafe_paths(self) -> None:
        self.assertEqual(MOD.validate_target_dir(".mcp"), Path(".mcp"))
        self.assertEqual(MOD.validate_target_dir(".agents/mcp"), Path(".agents/mcp"))
        for bad in ("", "   ", ".", "./", "../mcp", "/abs/path", "C:rel", "a/../b"):
            with self.assertRaises(MOD.McpGenError, msg=f"expected rejection for {bad!r}"):
                MOD.validate_target_dir(bad)

    def test_generates_all_three_client_configs_and_filters_dev_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "target"
            out.mkdir()

            # Pre-populate unrelated entries in each config to ensure preservation.
            (out / ".github").mkdir()
            (out / ".github" / "mcp.json").write_text(
                json.dumps({"mcpServers": {"custom": {"command": "echo"}}}),
                encoding="utf-8",
            )
            (out / ".vscode").mkdir()
            (out / ".vscode" / "mcp.json").write_text(
                json.dumps({"servers": {"custom": {"type": "stdio", "command": "echo"}}}),
                encoding="utf-8",
            )
            (out / ".agents").mkdir()
            (out / ".agents" / "mcp_config.json").write_text(
                json.dumps({"mcpServers": {"custom": {"command": "echo"}}}),
                encoding="utf-8",
            )

            self.assertEqual(MOD.run(["-o", str(out)]), 0)
            # Re-running with --check should now report up to date (0).
            self.assertEqual(MOD.run(["-o", str(out), "--check"]), 0)

            # Dev/test/evaluation artifacts must not be copied.
            self.assertFalse((out / ".mcp" / "md-analysis" / "tests").exists())
            self.assertFalse((out / ".mcp" / "md-analysis" / "md-analysis.md").exists())
            self.assertFalse((out / ".mcp" / "web-search" / "evaluation").exists())
            self.assertFalse((out / ".mcp" / "web-search" / "test_web_search_mcp.py").exists())
            self.assertFalse(
                (out / ".mcp" / "google-search" / "test_google_search_mcp.py").exists()
            )

            # Runtime artifacts must be copied.
            self.assertTrue((out / ".mcp" / "md-analysis" / "config.yaml").is_file())
            self.assertTrue((out / ".mcp" / "web-search" / "web_search_mcp.py").is_file())
            self.assertTrue((out / ".mcp" / "google-search" / "google_search_mcp.py").is_file())

            if os.name != "nt":
                mode = stat.S_IMODE((out / ".vscode" / "mcp.json").stat().st_mode)
                self.assertEqual(mode, 0o644)

            copilot = json.loads((out / ".github" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("custom", copilot["mcpServers"])
            self.assertEqual(copilot["mcpServers"]["md-analysis"]["type"], "stdio")
            self.assertEqual(copilot["mcpServers"]["md-analysis"]["tools"], ["*"])
            self.assertEqual(
                copilot["mcpServers"]["md-analysis"]["args"],
                [
                    "run",
                    "--project",
                    ".mcp/md-analysis",
                    "markdown-analysis-mcp",
                    "--root",
                    ".",
                    "--config",
                    ".mcp/md-analysis/config.yaml",
                ],
            )
            self.assertEqual(
                copilot["mcpServers"]["web-search"]["args"],
                ["run", "--script", ".mcp/web-search/web_search_mcp.py"],
            )
            self.assertEqual(
                copilot["mcpServers"]["google-search"]["args"],
                ["run", "--script", ".mcp/google-search/google_search_mcp.py"],
            )

            vscode = json.loads((out / ".vscode" / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("custom", vscode["servers"])
            self.assertEqual(vscode["servers"]["md-analysis"]["type"], "stdio")
            self.assertNotIn("tools", vscode["servers"]["md-analysis"])

            agy = json.loads((out / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("custom", agy["mcpServers"])
            self.assertNotIn("type", agy["mcpServers"]["md-analysis"])
            self.assertEqual(
                agy["mcpServers"]["md-analysis"]["args"],
                copilot["mcpServers"]["md-analysis"]["args"],
            )

    def test_bundle_files_excludes_generated_cache_and_env_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "sample-mcp"
            bundle.mkdir()
            (bundle / "server.py").write_text("print('ok')\n", encoding="utf-8")
            for dirname in (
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
                "pkg.egg-info",
            ):
                d = bundle / dirname
                d.mkdir()
                (d / "noise.txt").write_text("skip", encoding="utf-8")
            for fname in (
                "mod.pyc",
                "mod.pyo",
                "mod.pyd",
                ".DS_Store",
                "Thumbs.db",
                ".coverage",
                ".coverage.1",
                ".env",
                ".env.local",
            ):
                (bundle / fname).write_text("skip", encoding="utf-8")

            found = [p.relative_to(bundle).as_posix() for p in MOD.bundle_files(bundle)]
            self.assertEqual(found, ["server.py"])

    def test_dry_run_and_check_do_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fresh"
            out.mkdir()
            self.assertEqual(MOD.run(["-o", str(out), "--dry-run"]), 0)
            self.assertFalse((out / ".mcp").exists())
            self.assertEqual(MOD.run(["-o", str(out), "--check"]), 1)
            self.assertFalse((out / ".mcp").exists())

    def test_refuses_symlinked_destination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "proj"
            out.mkdir()
            real_dir = Path(tmp) / "elsewhere"
            real_dir.mkdir()
            try:
                os.symlink(real_dir, out / ".mcp")
            except OSError:
                self.skipTest("symlinks unavailable")
            self.assertEqual(MOD.run(["-o", str(out)]), 2)


if __name__ == "__main__":
    unittest.main()
