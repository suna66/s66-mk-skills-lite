# s66-mk-skills-lite Installer / Updater

Cross-platform (Windows / Linux / macOS) interactive installer and updater powered by `uv` and Python 3.11+ with zero third-party dependencies. Reuses `tools/rule-gen/generate-rules.py`, `tools/mcp-gen/generate-mcp.py`, and `tools/hook-gen/generate-hooks.py`.

## Launcher Scripts

Thin wrappers in the repository root that run `install.py` via `uv` and pass all arguments through (requires `uv`):

```bash
# macOS / Linux
./install.sh [options]
```

```powershell
# Windows (PowerShell or cmd)
.\install.ps1 [options]
.\install.bat [options]
```

The examples below use the equivalent `uv run` form.

## Interactive Usage

Run from the repository root:

```bash
uv run --project tools/installer tools/installer/install.py
```

The wizard prompts you for:

1. **Scope**: `Project` or `Global`
2. **Target agent(s)**: `GitHub Copilot`, `Google Antigravity`, `Claude Code` (checkbox selector, starts all checked)
3. **Component(s)**: `Rules`, `Skills`, `MCP servers`, `Hooks (opt-in guardrails)` (checkbox selector; `Rules`, `Skills`, and `MCP servers` start checked while `Hooks` starts unchecked as opt-in)
4. **Optional skills selection** (if `Skills` selected): checkbox selector (`↑/↓` or `j/k` to move, `Space` to toggle, `a` to toggle all, `Enter` to confirm, `Esc` to cancel; core `skills/` are always installed and all optional skills start unchecked so pressing `Enter` immediately installs core only)
5. **MCP selection** (if `MCP servers` selected): checkbox selector for server bundles under `mcp-server/` (starts all checked; all checkbox steps fall back to numbered input on non-TTY terminals)
6. Confirmation after previewing `CREATE` / `UPDATE` / `DELETE` actions

## Non-Interactive Usage

```bash
# Project install (all agents, rules + core skills + MCP)
uv run --project tools/installer tools/installer/install.py \
  --scope project -o ../my-project \
  --target copilot,antigravity,claude \
  --component rules,skills,mcp

# Global install for Claude Code (rules + all skills)
uv run --project tools/installer tools/installer/install.py \
  --scope global \
  --target claude \
  --component rules,skills \
  --skills-mode all

# Check drift without writing (0 = up to date, 1 = updates needed, 2 = error)
uv run --project tools/installer tools/installer/install.py \
  --scope project -o ../my-project \
  --target copilot --component all --check

# Install guardrail hooks (opt-in) into a project
uv run --project tools/installer tools/installer/install.py \
  --scope project -o ../my-project \
  --target copilot,antigravity,claude \
  --component hooks

# Preview without modifying files
uv run --project tools/installer tools/installer/install.py \
  --scope project -o ../my-project \
  --target antigravity --component mcp --mcp web-search --dry-run
```

## Destination Paths

### Project scope (`<project>`)

| Agent | Rules | Skills | MCP | Hooks |
|---|---|---|---|---|
| GitHub Copilot | `.github/copilot-instructions.md`, `.github/instructions/*.instructions.md` | `.github/skills/<name>/` | `.mcp/<server>/` + `.github/mcp.json` | `.github/hooks/scripts/mk_hook.py` + `.github/hooks/mk-hooks.json` |
| Google Antigravity | `.agents/rules/*.md` | `.agents/skills/<name>/` | `.mcp/<server>/` + `.agents/mcp_config.json` | `.agents/hooks/mk_hook.py` + `.agents/hooks.json` |
| Claude Code | `.claude/rules/*.md` | `.claude/skills/<name>/` | `.mcp/<server>/` + `.mcp.json` | `.claude/hooks/mk_hook.py` + `.claude/settings.json` |

### Global scope (`~`)

| Agent | Rules | Skills | MCP | Hooks |
|---|---|---|---|---|
| GitHub Copilot | `~/.copilot/copilot-instructions.md`, `~/.copilot/instructions/*.instructions.md` | `~/.copilot/skills/<name>/` | `~/.copilot/mcp/<server>/` + `~/.copilot/mcp_config.json` | `~/.copilot/hooks/scripts/mk_hook.py` + `~/.copilot/hooks/mk-hooks.json` |
| Google Antigravity | `~/.gemini/antigravity/rules/*.md` | `~/.gemini/antigravity/skills/<name>/` | `~/.gemini/antigravity/mcp/<server>/` + `~/.gemini/antigravity/mcp_config.json` | `~/.gemini/config/hooks/mk_hook.py` + `~/.gemini/config/hooks.json` |
| Claude Code | `~/.claude/rules/*.md` | `~/.claude/skills/<name>/` | `~/.claude/mcp/<server>/` + `~/.claude/mcp.json` | `~/.claude/hooks/mk_hook.py` + `~/.claude/settings.json` |

## Safety & Update Behavior

- **Idempotent updates**: identical files are left untouched; modified files are replaced atomically via temp files.
- **Preserves custom config**: unrelated entries inside existing MCP JSON config files are preserved when merging.
- **Managed rule cleanup**: only obsolete rule files carrying the `s66-mk-rules` marker comment are deleted.
- **Link protection**: symlinked and reparse-point source/destination paths are refused.
- **Cross-platform paths**: built with `pathlib.Path` and UTF-8 I/O.
