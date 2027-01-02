# s66-hook-gen

Generate and safely merge deterministic guardrail hooks (`hooks/mk_hook.py`)—`PreToolUse` enforcement and opt-in `PostToolUse` tracing—for **GitHub Copilot**, **Google Antigravity**, and **Claude Code**.

Zero third-party dependencies (Python 3.11+ standard library only).

## Rules enforced (`PreToolUse`)

| ID | Decision | Target |
| --- | :---: | --- |
| `HK-01` | `deny` | Sensitive files (`.env`, `.env.*` except `.env.example`/`.sample`/`.template`/`.dist`/`.schema`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `id_rsa`, `id_ed25519`, `*.tfstate*`) via file tools or shell path arguments/redirections |
| `HK-02` | `deny` | Destructive shell commands (`git push --force`/`-f`, `git reset --hard`, `git clean -f`, dangerous `rm -rf` targets, `curl`/`wget \| sh`, `mkfs*`, `dd of=/dev/*`) |
| `HK-03` | `ask` (`force_ask` on Antigravity) | Git/GitHub mutations requiring explicit approval (`git commit`, `git push`, `git merge`, `git rebase`, `git cherry-pick`, `git revert`, tag/branch mutations, `gh issue`/`pr`/`release`/`repo` mutations) |
| `HK-04` | `deny` | Writes to disallowed bloat directories (`docs/adr/`, `docs/changes/`, `docs/review/`, `docs/issues/`, `docs/qa/executions/`) |
| `HK-05` | `deny` | Writes to `.runner/`, `.chg/`, or `.s66-agent-report.md` when not ignored in `.gitignore` (inside Git-managed repositories) |

## Usage

```bash
# Preview changes for a project (all agents)
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py -o ../my-project --dry-run

# Install hooks into a project
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py -o ../my-project

# Check drift without writing (0 = up to date, 1 = updates needed, 2 = error)
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py -o ../my-project --target claude --check

# Global install for Antigravity
uv run --project tools/hook-gen tools/hook-gen/generate-hooks.py --scope global --target antigravity
```

## Destination Paths

| Agent | Scope | Script | Config | Merge behavior |
| --- | --- | --- | --- | --- |
| GitHub Copilot | Project | `.github/hooks/scripts/mk_hook.py` | `.github/hooks/mk-hooks.json` | Dedicated file |
| GitHub Copilot | Global | `~/.copilot/hooks/scripts/mk_hook.py` | `~/.copilot/hooks/mk-hooks.json` | Dedicated file |
| Google Antigravity | Project | `.agents/hooks/mk_hook.py` | `.agents/hooks.json` | Merges `"mk-devteam-guard"` key only |
| Google Antigravity | Global | `~/.gemini/config/hooks/mk_hook.py` | `~/.gemini/config/hooks.json` | Merges `"mk-devteam-guard"` key only |
| Claude Code | Project | `.claude/hooks/mk_hook.py` | `.claude/settings.json` | Merges managed entries in `hooks.PreToolUse` & `hooks.PostToolUse` |
| Claude Code | Global | `~/.claude/hooks/mk_hook.py` | `~/.claude/settings.json` | Merges managed entries in `hooks.PreToolUse` & `hooks.PostToolUse` |

## Opt-in Trace Logging & Summarizer

Tracing is **disabled by default** (observation-only `PostToolUse` hooks exit immediately when unset).

To record secret-redacted JSONL events to `.runner/trace.jsonl` (only when `.runner/` is ignored in `.gitignore`) or a custom path:

```bash
export MK_HOOK_TRACE=1
# Optional custom path:
# export MK_HOOK_TRACE_PATH=/tmp/mk-trace.jsonl

# Summarize collected events
python3 hooks/mk_hook.py --summarize .runner/trace.jsonl
python3 hooks/mk_hook.py --summarize .runner/trace.jsonl --json
```
