# mcp-gen

Copies local MCP server bundles from `mcp-server/` into `<output>/.mcp/` and generates/updates MCP configuration files for both GitHub Copilot (`.github/mcp.json`) and Google Antigravity (`.agents/mcp-config.json`). Follows the same safety model as `tools/rule-gen`: Python 3.11+, `uv`, and zero third-party dependencies.

## Layout

```text
git-root/
├── mcp-server/
│   ├── md-analysis/
│   └── web-search/
└── tools/mcp-gen/
    ├── generate-mcp.py
    ├── pyproject.toml
    └── README.md
```

## Usage

From the repository root:

```bash
# List available MCP server bundles
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py --list

# Copy all MCP servers to .mcp/ and generate .github/mcp.json & .agents/mcp-config.json
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o ../another-project

# Preview without writing files
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o ../another-project --dry-run

# Check whether destination files and configs are up to date (0=ok, 1=out of date, 2=error)
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o ../another-project --check

# Copy specific MCP server(s) only (repeatable)
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o ../another-project --mcp web-search --mcp md-analysis

# Custom relative destination directory
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py -o ../another-project --target-dir .agents/mcp
```

`-o` / `--output` defaults to the current working directory. Source bundles are read from `mcp-server/` two levels above `generate-mcp.py`.

## Generated Outputs

Running `generate-mcp.py` creates or updates:

1. **MCP server bundles**: `<output>/.mcp/<server-name>/` (customizable via `--target-dir`)
2. **GitHub Copilot**: `<output>/.github/mcp.json` (`servers` key, `"type": "stdio"`)
3. **Google Antigravity**: `<output>/.agents/mcp-config.json` (`mcpServers` key)

Existing unrelated entries inside `.github/mcp.json` and `.agents/mcp-config.json` are preserved when updating.

### Example: `.github/mcp.json`

```json
{
  "servers": {
    "md-analysis": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", ".mcp/md-analysis", "markdown-analysis-mcp", "--root", "."]
    },
    "web-search": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--script", ".mcp/web-search/web_search_mcp.py"]
    }
  }
}
```

### Example: `.agents/mcp-config.json`

```json
{
  "mcpServers": {
    "md-analysis": {
      "command": "uv",
      "args": ["run", "--project", ".mcp/md-analysis", "markdown-analysis-mcp", "--root", "."]
    },
    "web-search": {
      "command": "uv",
      "args": ["run", "--script", ".mcp/web-search/web_search_mcp.py"]
    }
  }
}
```

## Behavior & Safety

- Excludes `__pycache__/`, `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `*.egg-info/`, `*.pyc`, and `*.pyo`.
- Identical destination files are left untouched; differing files are overwritten.
- Extra files already present in the destination are not deleted.
- Refuses symlinked or reparse-point source/destination paths.
- Refuses destinations that overlap or contain the source `mcp-server/` directory.
- Validates all planned paths before writing; replaces each file atomically via a temporary file.
