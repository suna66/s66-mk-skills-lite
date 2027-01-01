#!/usr/bin/env python3
"""Unit and integration tests for scripts/repo_probe.py and shared script distribution."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROBE_PATH = REPO_ROOT / "scripts" / "repo_probe.py"
RULE_GEN_PATH = REPO_ROOT / "tools" / "rule-gen" / "generate-rules.py"
INSTALLER_PATH = REPO_ROOT / "tools" / "installer" / "install.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


probe = _load_module("repo_probe", PROBE_PATH)


class RepoProbeTests(unittest.TestCase):
    def test_non_git_workspace_and_sensitive_files_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("/.runner/\n/.chg/\n", encoding="utf-8")
            (root / ".env").write_text("SECRET_TOKEN=super-secret-value\n", encoding="utf-8")
            (root / "terraform.tfstate").write_text('{"secret":"do-not-read"}', encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({
                    "name": "sample",
                    "scripts": {"test": "vitest", "lint": "eslint ."},
                    "dependencies": {"aws-cdk-lib": "^2.150.0"},
                }),
                encoding="utf-8",
            )
            (root / "package-lock.json").write_text("{}", encoding="utf-8")
            (root / "infra").mkdir()
            (root / "infra" / "main.tf").write_text('provider "aws" {}\n', encoding="utf-8")
            (root / "infra" / "app.bicep").write_text("param loc string\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "index.ts").write_text("export const x = 1;\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "index.test.ts").write_text("test('ok', () => {});\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("# Agents\n\n## Language\n- Conversation: Japanese\n", encoding="utf-8")
            (root / "docs" / "design").mkdir(parents=True)
            (root / "docs" / "design" / "overview.md").write_text("# Overview\n", encoding="utf-8")
            (root / ".chg").mkdir()
            (root / ".chg" / "20261231-init.md").write_text(
                "- [x] done item\n- [ ] open item\n", encoding="utf-8"
            )
            (root / ".agents" / "skills" / "mk-spec").mkdir(parents=True)
            (root / ".agents" / "skills" / "mk-spec" / "SKILL.md").write_text("# noise\n", encoding="utf-8")
            (root / ".github" / "skills" / "mk-spec").mkdir(parents=True)
            (root / ".github" / "skills" / "mk-spec" / "SKILL.md").write_text("# noise\n", encoding="utf-8")
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")

            report = probe.build_report(root)
            compact = probe.format_compact(report)

            self.assertFalse(report["git"]["is_git_repo"])
            self.assertTrue(report["gitignore"]["ignores_runner"])
            self.assertTrue(report["gitignore"]["ignores_chg"])
            self.assertIn("AWS CDK", report["scan"]["iac_platforms"])
            self.assertIn("Terraform/OpenTofu", report["scan"]["iac_platforms"])
            self.assertIn("AWS (Terraform)", report["scan"]["iac_platforms"])
            self.assertIn("Azure Bicep", report["scan"]["iac_platforms"])
            self.assertIn(".github/workflows/ci.yml", report["scan"]["ci_files"])
            # Generated agent skill copies must not inflate Markdown counts
            self.assertEqual(report["scan"]["languages"].get("Markdown"), 2)
            self.assertIn("package.json", report["commands"]["npm_scripts"])
            self.assertEqual(report["mk_docs"]["open_chg"][0]["done"], 1)
            self.assertEqual(report["mk_docs"]["open_chg"][0]["total"], 2)
            self.assertNotIn("super-secret-value", compact)
            self.assertNotIn("do-not-read", compact)
            self.assertIn("Conversation: Japanese", compact)

    def test_target_escape_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                probe.build_report(Path(tmp), "../outside")

    def test_target_subdirectory_scoping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backend").mkdir()
            (root / "backend" / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (root / "frontend").mkdir()
            (root / "frontend" / "app.ts").write_text("export const a = 1;\n", encoding="utf-8")

            report = probe.build_report(root, "backend")
            self.assertEqual(report["target"], "backend")
            self.assertEqual(report["scan"]["languages"], {"Python": 1})

    def test_git_probe_unborn_committed_and_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(root), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(root), check=True, capture_output=True)

            unborn = probe.probe_git(root)
            self.assertTrue(unborn["is_git_repo"])
            self.assertFalse(unborn["has_commits"])
            self.assertEqual(unborn["branch"], "main")
            self.assertEqual(unborn["dirty_count"], 0)

            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.py"], cwd=str(root), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)

            (root / "a.py").write_text("x = 2\n", encoding="utf-8")
            (root / "b.py").write_text("y = 1\n", encoding="utf-8")
            dirty = probe.probe_git(root)
            self.assertTrue(dirty["is_git_repo"])
            self.assertTrue(dirty["has_commits"])
            self.assertEqual(dirty["branch"], "main")
            self.assertEqual(dirty["dirty_count"], 2)
            self.assertTrue(any("a.py" in item for item in dirty["dirty_sample"]))
            self.assertTrue(any("b.py" in item for item in dirty["dirty_sample"]))

    def test_rule_gen_bundle_exclusions_filter_generated_and_env_files(self) -> None:
        rule_gen = _load_module("rule_gen_exclusions", RULE_GEN_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "sample-skill"
            bundle.mkdir()
            (bundle / "SKILL.md").write_text("# skill\n", encoding="utf-8")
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
                "a.pyc",
                "a.pyo",
                "a.pyd",
                ".DS_Store",
                "Thumbs.db",
                ".coverage",
                ".coverage.1",
                ".env",
                ".env.local",
            ):
                (bundle / fname).write_text("skip", encoding="utf-8")

            self.assertEqual(
                [p.relative_to(bundle).as_posix() for p in rule_gen.skill_files(bundle)],
                ["SKILL.md"],
            )
            (bundle / "tests").mkdir()
            (bundle / "tests" / "test_x.py").write_text("skip", encoding="utf-8")
            (bundle / "test_root.py").write_text("skip", encoding="utf-8")
            self.assertEqual(
                [p.relative_to(bundle).as_posix() for p in rule_gen.shared_script_files(bundle)],
                ["SKILL.md"],
            )

    def test_rule_gen_and_installer_sync_shared_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_rule_gen = Path(tmp) / "via-rule-gen"
            out_rule_gen.mkdir()
            res = subprocess.run(
                [
                    sys.executable,
                    str(RULE_GEN_PATH),
                    "--output",
                    str(out_rule_gen),
                    "--with-skills",
                    "--with-claude",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            for base in (".github/skills", ".agents/skills", ".claude/skills"):
                shared_dir = out_rule_gen / base / "_shared" / "scripts"
                self.assertTrue((shared_dir / "repo_probe.py").is_file(), f"missing in {base}")
                self.assertTrue((shared_dir / "run_checks.py").is_file(), f"missing in {base}")
                self.assertTrue((shared_dir / "pack_diff.py").is_file(), f"missing in {base}")
                self.assertTrue((shared_dir / "report_feedback.py").is_file(), f"missing in {base}")
                self.assertTrue((shared_dir / "check_hygiene.py").is_file(), f"missing in {base}")
                self.assertFalse((shared_dir / "tests").exists(), f"tests leaked into {base}")

            # --check must pass cleanly right after install
            chk = subprocess.run(
                [
                    sys.executable,
                    str(RULE_GEN_PATH),
                    "--output",
                    str(out_rule_gen),
                    "--with-skills",
                    "--with-claude",
                    "--check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, msg=chk.stderr + chk.stdout)

            # Installer non-interactive project install & --check
            out_installer = Path(tmp) / "via-installer"
            out_installer.mkdir()
            inst = subprocess.run(
                [
                    sys.executable,
                    str(INSTALLER_PATH),
                    "--scope",
                    "project",
                    "-o",
                    str(out_installer),
                    "--target",
                    "copilot,antigravity,claude",
                    "--component",
                    "skills",
                    "--skills-mode",
                    "all",
                    "-y",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(inst.returncode, 0, msg=inst.stderr + inst.stdout)
            for base in (".github/skills", ".agents/skills", ".claude/skills"):
                shared_dir = out_installer / base / "_shared" / "scripts"
                self.assertTrue((shared_dir / "repo_probe.py").is_file())
                self.assertTrue((shared_dir / "run_checks.py").is_file())
                self.assertTrue((shared_dir / "pack_diff.py").is_file())
                self.assertTrue((shared_dir / "report_feedback.py").is_file())
                self.assertTrue((shared_dir / "check_hygiene.py").is_file())
                self.assertTrue((out_installer / base / "mk-auto" / "SKILL.md").is_file())
                self.assertFalse((shared_dir / "tests").exists())

                # Target-resolved _shared/scripts path expansion
                review_md = (out_installer / base / "mk-review" / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(f"{base}/_shared/scripts/pack_diff.py", review_md)
                self.assertNotIn("../_shared/scripts/", review_md)

                # Claude-only frontmatter extensions must stay scoped to .claude/skills
                security_md = (out_installer / base / "mk-security" / "SKILL.md").read_text(encoding="utf-8")
                auto_md = (out_installer / base / "mk-auto" / "SKILL.md").read_text(encoding="utf-8")
                agents_md = (out_installer / base / "mk-agents" / "SKILL.md").read_text(encoding="utf-8")
                if base == ".claude/skills":
                    self.assertIn("context: fork", review_md)
                    self.assertIn("context: fork", security_md)
                    self.assertIn("disable-model-invocation: true", security_md)
                    self.assertIn("disable-model-invocation: true", auto_md)
                    self.assertIn("disable-model-invocation: true", agents_md)
                    self.assertIn("argument-hint:", review_md)
                else:
                    self.assertNotIn("context: fork", review_md)
                    self.assertNotIn("disable-model-invocation:", auto_md)
                    self.assertNotIn("argument-hint:", review_md)

            inst_chk = subprocess.run(
                [
                    sys.executable,
                    str(INSTALLER_PATH),
                    "--scope",
                    "project",
                    "-o",
                    str(out_installer),
                    "--target",
                    "copilot,antigravity,claude",
                    "--component",
                    "skills",
                    "--skills-mode",
                    "all",
                    "--check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(inst_chk.returncode, 0, msg=inst_chk.stderr + inst_chk.stdout)


if __name__ == "__main__":
    unittest.main()
