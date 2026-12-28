# copy-skills

Copies generated `.github` and `.agents` directories from the repository root (for example, created by `rule-gen`) into a target project directory, overwriting existing files whose contents differ. Requires Python 3.11+, `uv`, and zero third-party dependencies.

## Usage

From the repository root using `uv`:

```bash
# Copy .github and .agents into a target project (overwrites differing files)
uv run --project tools/copy-skills tools/copy-skills/copy_skills.py ../my-project

# Equivalent using -o / --output
uv run --project tools/copy-skills tools/copy-skills/copy_skills.py -o ../my-project

# Preview planned operations without writing files
uv run --project tools/copy-skills tools/copy-skills/copy_skills.py ../my-project --dry-run
```

## Behavior & safety

- Copies all regular files under `.github` and `.agents` at the source root, except MCP configuration files (`.github/mcp.json`, `.agents/mcp_config.json`), which are managed together with `.mcp/` bundles by `tools/mcp-gen`. Missing directories are skipped (exits with code `2` if neither exists).
- Skips identical files and overwrites differing files atomically.
- Refuses symlinks and destinations inside the source repository; ignores `__pycache__`, `.pyc`, `.pyo`, and `.DS_Store`.
