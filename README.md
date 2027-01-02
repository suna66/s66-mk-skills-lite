# MK Dev Team Lite

**Your AI-Powered Software Development Team (Lite)**

**Not just AI coding. A structured AI software development team.**

`mk-devteam-lite` is a collection of **9 core/workflow Agent Skills (`skills/`), 8 optional skills (`optional-skills/`), and reusable coding rules** that bring the roles and workflows of a software development team into your AI coding agent. From defining requirements to design, implementation, testing, review, verification, bug investigation, reverse engineering, GitHub Issue formatting, client-facing deliverables, pre-project research, planning, deep security auditing, spec-to-code completeness audits, code optimization, and low-risk end-to-end local orchestration, each skill has a focused responsibility.

Built with **MK Skills**, following the [Agent Skills specification](https://agentskills.io/). Designed for **GitHub Copilot**, **Antigravity**, and **Claude Code**. Skills define workflows; rules define coding conventions and constraints. You can adopt either independently.

**Lightweight workflow skills, optional utilities, and coding rules for AI-assisted software development**

`mk-devteam-lite` is a standalone, lean workflow built around three principles: **one source of truth**, **low token overhead**, and **zero stale documents**. It works out of the box even without an external Issue tracker—and tracks design-to-implementation progress via gitignored `.chg/YYYYMMDD-<slug>.md` checklists without requiring `git diff`.

## Core concepts

- **Single source of truth (SSOT):** `docs/design/<feature>.md` holds external behavior, API/DB contracts, state transitions, permissions, acceptance criteria (`AC-*`), and brief `## Decisions` notes. No type definitions or pseudocode.
- **Ephemeral request tickets:** `docs/spec/<slug>.md` acts as a local Issue ticket from request through implementation and review. Delete it once approved and complete (**files in `docs/spec/` = open work**). If your project uses external Issues, use the Issue body instead—never maintain both.
- **Git-independent change checklists (`.chg/`):** When `mk-design` updates `docs/design/`, it writes a gitignored checklist `.chg/YYYYMMDD-<slug>.md` (`- [ ]`). `mk-implement` checks off verified items (`- [x]` + modified file paths), `mk-review` verifies completion, and the file is deleted after approval.
- **Source code is the detailed design:** Module structure, types, algorithms, error handling, and automated tests live in code.
- **Read-only boundaries & safety gates:** `mk-qa`, `mk-tester`, and `mk-review` never modify source code or authoritative docs. Destructive actions, production execution, unapproved `git commit`/`push`, and secret exposure are prohibited.

## Workflow skills (`skills/`, 9)

The daily core loop is **`mk-spec` → `mk-design` → `mk-implement` → `mk-review`**.

| Skill | Usage | Role | Main output |
| --- | --- | --- | --- |
| [`mk-agents`](skills/mk-agents/SKILL.md) | Setup / changes | Document conventions, commands, and `.runner/` / `.chg/` gitignore checks | `AGENTS.md` |
| [`mk-spec`](skills/mk-spec/SKILL.md) | **Core** | Draft/refine request tickets and open questions | `docs/spec/<slug>.md` (or external Issue) |
| [`mk-design`](skills/mk-design/SKILL.md) | **Core** | Update the single SSOT (`docs/design/*.md`, AC, `## Decisions`) and emit `.chg/` checklist | `docs/design/*.md` + `.chg/YYYYMMDD-<slug>.md` |
| [`mk-implement`](skills/mk-implement/SKILL.md) | **Core** | Implement code & tests with TDD and check off `.chg/` items | Source code, tests & `.chg/` progress |
| [`mk-review`](skills/mk-review/SKILL.md) | **Core** | Review `git diff` or `.chg/` changes against `spec` / `design` (read-only) | Chat / PR comment |
| [`mk-qa`](skills/mk-qa/SKILL.md) | Optional | Design table-format E2E / manual QA cases before coding | `docs/qa/<feature>.md` |
| [`mk-tester`](skills/mk-tester/SKILL.md) | Optional | Run `docs/qa/` cases against live Web UI / HTTP APIs | Summary (chat) + `.runner/` |
| [`mk-fix`](skills/mk-fix/SKILL.md) | Optional | Investigate unclear bugs and propose a fix plan for approval | Chat output |
| [`mk-reverse`](skills/mk-reverse/SKILL.md) | Optional / Bootstrap | Reverse-engineer undocumented code into `docs/reverse/` drafts to bootstrap `docs/design/` | `docs/reverse/` (temporary) |

## Optional skills (`optional-skills/`, 8)

Adopt individually as needed without adding always-loaded `description` overhead to projects that do not need them. The PMO/Lead and Deep Audit skills are **standalone** (they work on any user-designated files/folders outside the `mk-devteam-lite` layout) and output to chat by default unless an output file is explicitly specified:

| Skill | Category | Role | Main output |
| --- | --- | --- | --- |
| [`mk-auto`](optional-skills/mk-auto/SKILL.md) | Orchestration | End-to-end local loop (`mk-spec` → `mk-design` → `mk-implement` → `mk-review`) for tools and small-to-medium changes with one-shot pre-flight approval, hard stops, and zero Git mutations | Orchestrated artifacts + handoff report |
| [`mk-issue`](optional-skills/mk-issue/SKILL.md) | Utility | Format source documents as GitHub Issue drafts (and optionally post via `gh` after approval) | Chat Markdown / GitHub Issue |
| [`mk-docs`](optional-skills/mk-docs/SKILL.md) | Utility | Generate client-facing / handover deliverable documents (spec, design, ops, test report; single or split) | `docs/deliverables/` (or user path / chat) |
| [`mk-research`](optional-skills/mk-research/SKILL.md) | PMO & Lead | Pre-project research: comparable benchmarks, legal/security/external lead times, assumptions & constraints | Chat output (or user-designated file) |
| [`mk-plan`](optional-skills/mk-plan/SKILL.md) | PMO & Lead | Audit effort/cost estimates (omissions & optimism bias) and design master schedule, WBS, critical path, and buffers | Chat output (or user-designated file) |
| [`mk-security`](optional-skills/mk-security/SKILL.md) | Deep Audit | Deep local read-only security audit across dependencies/tools, Web/API/mobile code, and multi-cloud IaC (AWS CDK/CFn, Terraform, Azure Bicep/ARM, GCP, Docker/CI) | Chat output (or user-designated file) |
| [`mk-audit`](optional-skills/mk-audit/SKILL.md) | Deep Audit | Spec/design-to-code implementation completeness audit with focused detection of missing validation, authz, state, and error checks | Chat output (or user-designated file) |
| [`mk-optimize`](optional-skills/mk-optimize/SKILL.md) | Deep Audit | Read-only code analysis for unnecessary implementation, redundant logic, simplification opportunities, and performance/resource improvements | Chat output (or user-designated file) |

## Standard workflows

Pick the lightest route that matches the change size and risk:

| Size | Typical change | Route |
| --- | --- | --- |
| **S (Small)** | Localized fix, copy tweak, small refactor | `mk-implement` → `mk-review` |
| **M (Medium)** | Existing feature change without DB/auth/API/infra contract changes | `mk-spec` → [confirm] → `mk-implement` → `mk-review` → [approve] → delete spec |
| **L (Large)** | New feature or DB/auth/API/infra (e.g., AWS) contract changes | `mk-spec` → [confirm] → `mk-design` *(emits `.chg/`)* → [confirm] → (`mk-qa`) → `mk-implement` *(checks off `.chg/`)* → (`mk-tester`) → `mk-review` → [approve] → delete spec & `.chg/` |

### Initial setup (`mk-agents`)

After [installing](#installation) rules and skills into your project, run `mk-agents` to create `AGENTS.md` (and verify `.gitignore` excludes `/.runner/` and `/.chg/`):

- **New (greenfield) project:** Pass a 1–3 line project overview, planned tech stack, and any layout/convention rules in your prompt:

  ```text
  /mk-agents We are building a game engine with React and Three.js. Keep application code in app/ and helper tools in tools/. Please set up AGENTS.md.
  ```

  `mk-agents` confirms `## Language` and creates a starter `AGENTS.md` (marking user-specified stack/layout as **planned** and leaving uncreated commands as **TBD**, without scaffolding code or fabricating tooling). Once scaffolding and commands are established (manually or via `mk-spec` → `mk-design` → `mk-implement`), re-run `mk-agents` to record the confirmed stack, layout, and verified commands.
- **Existing project:** Run `/mk-agents` directly so it inspects existing manifests, configs, CI, and layout to generate `AGENTS.md`. If `docs/design/` does not exist yet, follow up with **Bootstrap** below.

### Bug fixes

- Clear, localized defect: Size **S** (`mk-implement` directly)
- Unclear or hard-to-reproduce defect: `mk-fix` → [approve] → `mk-implement` → (`mk-tester`) → `mk-review`

### Bootstrap (no `docs/design/` yet)

```text
mk-reverse → [confirm] → mk-design (promote into docs/design/) → [approve] → delete docs/reverse/
```

### Parallel team development

- **Granular `docs/design/<feature>.md`:** Split design files by cohesive feature/domain boundary rather than growing a monolithic file, minimizing merge conflicts when multiple branches update specs in parallel.
- **Cross-environment `.chg/` handoff:** Keep `.chg/` gitignored to avoid stale checklist clutter in Git history. When handing off in-progress work across teammates, machines, worktrees, or cloud agents, mirror the checklist items in the PR description or external Issue body instead of committing `.chg/`.

## Target project layout

```text
<project-root>/
├── AGENTS.md                 # Conventions, commands, and safety rules only (no specs or volatile paths)
├── .runner/                  # (gitignored) Raw logs and screenshots from mk-tester
├── .chg/                     # (gitignored) Ephemeral design-change checklists (YYYYMMDD-<slug>.md)
├── docs/
│   ├── design/               # [SSOT] External spec, contracts, AC, and ## Decisions
│   │   ├── overview.md
│   │   └── <feature>.md
│   ├── spec/                 # [Ephemeral] Open request tickets (deleted on completion)
│   │   └── <slug>.md
│   └── qa/                   # [Optional] E2E / manual cases (1 row = 1 case)
│       └── <feature>.md
├── app/                      # [Default] Applications, REST APIs, services (app/<name>/ if multiple)
├── lib/                      # [Default] Libraries, shared packages, SDKs (lib/<name>/ if multiple)
├── infra/                    # [Default] IaC (AWS CDK, Terraform/OpenTofu, Bicep, etc.)
└── tools/                    # [Default] Helper CLIs / utilities (or scripts/ for standalone scripts)
```

For newly scaffolded projects or newly added artifact categories, skills place generated code and manifests into purpose-based folders (`app/`, `lib/`, `infra/`, `tools/`) instead of the repository root—unless overridden by explicit user paths, `AGENTS.md` / `docs/design/`, or an existing repository layout.

Intentionally omitted: `docs/INDEX.md`, `docs/changes/CHG-*.md`, `docs/adr/`, `docs/qa/executions/`, `docs/review/`, `docs/issues/`, and heavy numbering schemes.

## Prerequisites

Runtime requirements depend on which components you use:

| Component / Usage | Required runtime | Notes |
| --- | --- | --- |
| **Skills & rules (manual copy only)** | None | Only a supported AI coding agent (**GitHub Copilot**, **Antigravity**, or **Claude Code**). |
| **Installer & generator tools** (`install.sh` / `.ps1` / `.bat`, `tools/installer`, `tools/rule-gen`, `tools/mcp-gen`, `tools/hook-gen`) | [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (Python 3.11+) | Zero third-party dependencies. `uv` can automatically manage Python 3.11+ if not already installed. |
| **Bundled local MCP servers** (`mcp-server/md-analysis`, `web-search`, `google-search`) | [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (Python 3.11+) | Launched via `"command": "uv"` in generated MCP configs; dependencies (`pyproject.toml` / PEP 723) are fetched on first run (network access required initially). `google-search` also requires Gemini / Vertex AI credentials—see [`mcp-server/google-search/README.md`](mcp-server/google-search/README.md). |
| **Shared helper scripts & guardrail hooks** (`scripts/*.py` → `_shared/scripts/`, `hooks/mk_hook.py`) | **Python 3.11+** (`python3` on `PATH`) | Standard library only (no `uv` required to run). Invoked directly as `python3 ...` by skills or agent hooks when installed. |
| **Optional external tools** | `git`, `gh`, `Node.js` (`npx`) / `uvx` | `git`: optional (`.chg/` works without Git), used by `mk-review` / `pack_diff.py` for diffs. `gh`: only for `mk-issue` remote create/update or GitHub Issue references. `npx` / `uvx`: only if adding the optional external MCP servers listed in [`tools/mcp-gen/README.md`](tools/mcp-gen/README.md). |

## Installation

### Interactive installer / updater (recommended)

Use the launcher scripts in the repository root (requires `uv` and Python 3.11+) to interactively choose **Project / Global**, target agents (**GitHub Copilot / Google Antigravity / Claude Code**), and components (**Rules / Skills / MCP servers / opt-in Hooks**):

```sh
# macOS / Linux
./install.sh
```

```powershell
# Windows (PowerShell)
.\install.ps1
```

```bat
:: Windows (cmd)
install.bat
```

You can also invoke `install.py` directly via `uv`:

```sh
uv run --project tools/installer tools/installer/install.py
```

Non-interactive examples (arguments are passed through by the launcher scripts):

```sh
# Install rules, core skills, and MCP servers into a project
./install.sh \
  --scope project -o "../my-project" \
  --target copilot,antigravity,claude \
  --component rules,skills,mcp

# Check whether installed files are up to date (0 = ok, 1 = updates needed, 2 = error)
./install.sh \
  --scope project -o "../my-project" \
  --target copilot --component all --check
```

See [`tools/installer/README.md`](tools/installer/README.md) for all options and Project/Global destination paths.

### Install rules and skills together

Use `tools/rule-gen` (Python 3.11+, `uv`) to generate coding rules from `rules/` and copy the 9 workflow skills from `skills/` into `.github/` and `.agents/` of a target project:

```sh
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --output "../my-project" --with-skills --dry-run
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --output "../my-project" --with-skills
```

To install all skills—including optional utility skills from `optional-skills/`—use `--with-all`, or select individual optional skills with `--optional-skill <name>` (repeatable, e.g., `--optional-skill mk-docs`):

```sh
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --output "../my-project" --with-all
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --output "../my-project" --with-skills --optional-skill mk-docs
```

Pass `--with-claude` to also generate `.claude/rules/` (and copy selected skills to `.claude/skills/`).

### Install local MCP servers

Use `tools/mcp-gen` (Python 3.11+, `uv`) to copy local MCP server bundles from `mcp-server/` (`md-analysis`, `web-search`, `google-search`) into `<output>/.mcp/` and generate/update MCP configs for GitHub Copilot CLI (`.github/mcp.json`), VS Code (`.vscode/mcp.json`), and Antigravity CLI (`.agents/mcp_config.json`):

```sh
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o "../my-project" --dry-run
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o "../my-project"
```

### Install guardrail hooks (opt-in)

Use `tools/hook-gen` (Python 3.11+, `uv`)—or select **Hooks** in `./install.sh` / pass `--component hooks`—to install deterministic `PreToolUse` guardrail hooks (`hooks/mk_hook.py`) across GitHub Copilot (`.github/hooks/mk-hooks.json`), Google Antigravity (`.agents/hooks.json`), and Claude Code (`.claude/settings.json`), preserving existing custom hook configs:

```sh
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py -o "../my-project" --dry-run
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py -o "../my-project"
```

See [`tools/hook-gen/README.md`](tools/hook-gen/README.md) for the enforced rules (`HK-01`–`HK-05`) and Project/Global destination paths.

### Install individual skills

Copy each selected skill folder into your agent's skills directory:

| Agent | Project path |
| --- | --- |
| GitHub Copilot | `.github/skills/<skill-name>/` |
| Antigravity | `.agents/skills/<skill-name>/` |
| Claude Code | `.claude/skills/<skill-name>/` |

```sh
# Bash example: copy workflow skills (and optionally selected utility skills) into .github/skills/
mkdir -p .github/skills
cp -R /path/to/mk-devteam-lite/skills/* .github/skills/
# Optional utilities:
cp -R /path/to/mk-devteam-lite/optional-skills/mk-docs .github/skills/
```

```powershell
# PowerShell example: copy all skills into .github/skills/
New-Item -ItemType Directory -Force -Path '.github\skills' | Out-Null
Copy-Item -Recurse -LiteralPath (Get-ChildItem 'C:\path\to\mk-devteam-lite\skills' -Directory).FullName -Destination '.github\skills'
```

## Shared helper scripts (non-LLM)

Installed automatically into `<skills-root>/_shared/scripts/` alongside skills (e.g., `.agents/skills/_shared/scripts/`, `.github/skills/_shared/scripts/`, `.claude/skills/_shared/scripts/`):

- **`scripts/repo_probe.py`** (Python 3.11+, standard library only): Read-only single-pass probe that reports Git state, `.gitignore` coverage, top-level layout, detected languages/manifests/lockfiles/CI/IaC/mobile platforms, documented commands, and `mk-devteam-lite` doc/hygiene state in compact text or JSON—cutting initial LLM exploration tokens across `mk-agents`, `mk-reverse`, `mk-auto`, `mk-security`, `mk-optimize`, and `mk-docs`.
- **`scripts/run_checks.py`** (Python 3.11+, standard library only): Token-efficient runner for lint/typecheck/build/test commands (`mk-implement`, `mk-auto`, `mk-fix`). Strips ANSI noise, redacts secret-like strings, prints compact summaries on pass, collapses vendor stack frames on failure, and saves full redacted logs under `.runner/checks/` only when `.runner/` is already gitignored.
- **`scripts/pack_diff.py`** (Python 3.11+, standard library only): Read-only review context packer (`mk-review`, `mk-auto`). Bundles lockfile/generated-filtered Git diffs, untracked file previews, `.chg/` checklist-vs-diff alignment checks, linked `docs/spec/` and `docs/design/#section` excerpts, and redacted secret alerts in one pass.
- **`scripts/report_feedback.py`** (Python 3.11+, standard library only): Opt-in local skill feedback logger. Add `/.s66-agent-report.md` to your project's `.gitignore` to opt in; when an agent encounters a genuine skill/script issue (`bug`, `gap`, `friction`, `trigger`), it silently logs an abstracted, secret-redacted entry (deduplicating repeated items with counts) even from read-only skills. Run with `--summarize` to aggregate logged feedback for future skill improvements.
- **`scripts/check_hygiene.py`** (Python 3.11+, standard library only): Verifies:
  - `.runner/` and `.chg/` are ignored in `.gitignore`
  - Remaining `docs/spec/*.md` tickets and `.chg/YYYYMMDD-<slug>.md` checklists (with progress counts and existence of referenced `source_spec` / `target_design` / `target_qa` paths)
  - Existence of `source_design` paths referenced in `docs/qa/*.md`
  - Disallowed directories (`docs/adr/`, `docs/changes/`, `docs/review/`, `docs/issues/`, `docs/qa/executions/`) are not accumulating files

```sh
python3 /path/to/mk-devteam-lite/scripts/repo_probe.py --root .
python3 /path/to/mk-devteam-lite/scripts/run_checks.py --root . -- pytest -q
python3 /path/to/mk-devteam-lite/scripts/pack_diff.py --root .
python3 /path/to/mk-devteam-lite/scripts/report_feedback.py --root . --summarize
python3 /path/to/mk-devteam-lite/scripts/check_hygiene.py --root .
```

## Repository contents

- `install.sh`, `install.ps1`, `install.bat`: Root launcher scripts for `tools/installer/install.py` (macOS/Linux, Windows PowerShell, Windows cmd)
- `skills/`: The 9 core/workflow installable skills
- `optional-skills/`: Optional orchestration, utility, PMO/Lead, and deep audit skills (`mk-auto`, `mk-issue`, `mk-docs`, `mk-research`, `mk-plan`, `mk-security`, `mk-audit`, `mk-optimize`) installed selectively
- `rules/`: Source coding rules (`core/` and `language/`)
- `hooks/`: Deterministic `PreToolUse` guardrail hook engine and opt-in JSONL tracer/summarizer (`mk_hook.py`, Python stdlib only)
- `evals/`: Minimal deterministic & live Eval suite (`runner.py`, `graders.py`, `fixtures/`, `cases/`, `hidden_tests/`) for regression-testing skills, rules, and hooks
- `mcp-server/`: Local stdio MCP servers (`md-analysis`, `web-search`, `google-search`)
- `tools/installer/`: Interactive cross-platform installer/updater (`Project` / `Global`, `Copilot` / `Antigravity` / `Claude Code`, `Rules` / `Skills` / `MCP` / opt-in `Hooks`)
- `tools/rule-gen/`: Rule generator (`--with-skills`, `--with-all`, `--optional-skill`)
- `tools/mcp-gen/`: MCP server bundle installer & config generator (`.github/mcp.json`, `.vscode/mcp.json`, `.agents/mcp_config.json`)
- `tools/hook-gen/`: Guardrail hook installer & safe config merger (`.github/hooks/mk-hooks.json`, `.agents/hooks.json`, `.claude/settings.json`)
- `tools/refactor-skill/`: Maintainer skill for refining Agent Skills
- `scripts/`: Non-LLM shared helper scripts (`repo_probe.py`, `run_checks.py`, `pack_diff.py`, `report_feedback.py`, `check_hygiene.py`) automatically synced to `<skills-root>/_shared/scripts/` when installing skills
- `docs/artifact-dictionary.md`: Single canonical artifact and boundary dictionary

## License

[MIT](LICENSE)
