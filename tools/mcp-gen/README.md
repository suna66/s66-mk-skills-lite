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


### Appendix: Recommended MCP Configuration

The following optional external MCP servers complement the `md-analysis` and `web-search` bundles distributed by `mcp-gen`. **These are recommendations only; they do not extend the generation scope of `generate-mcp.py`.** Merge them into existing configuration files. As described above, `mcp-gen` preserves unrelated existing entries.

| MCP | Purpose |
|---|---|
| drawio | Create and edit diagrams |
| serena | Analyze source-code structure and assist with edits |
| vitest | Run frontend unit tests and analyze results |
| playwright | Automate browser interactions and UI/E2E tests |
| context7 | Retrieve library documentation |
| chrome-devtools | Debug browsers and analyze network activity and performance |

#### Google Antigravity: Add to `.agents/mcp-config.json`

This example contains **only the six optional servers**. Merge the entries under `mcpServers` without removing the existing `md-analysis` and `web-search` entries.

```json
{
  "mcpServers": {
    "drawio": {
      "command": "npx",
      "args": ["-y", "@drawio/mcp"],
      "env": {}
    },
    "serena": {
      "command": "uvx",
      "args": [
        "--from", "serena-agent", "serena", "start-mcp-server",
        "--context", "ide", "--agent-interface", "REPL", "--project", "."
      ],
      "env": {}
    },
    "vitest": {
      "command": "npx",
      "args": ["-y", "@djankies/vitest-mcp"]
    },
    "playwright": {
      "command": "npx",
      "args": ["-y", "@playwright/mcp@latest"],
      "env": {}
    },
    "context7": {
      "command": "npx",
      "args": ["-y", "@upstash/context7-mcp@latest"],
      "env": {}
    },
    "chrome-devtools": {
      "command": "npx",
      "args": [
        "-y", "chrome-devtools-mcp@latest",
        "--no-usage-statistics", "--no-performance-crux"
      ],
      "env": {}
    }
  }
}
```

#### GitHub Copilot: Add to `.github/mcp.json`

As in the generated configuration example above, GitHub Copilot uses the top-level `servers` key and requires `"type": "stdio"` for each server. Keep the `command`, `args`, and `env` values shown above. **Do not paste the `mcpServers` object directly into `.github/mcp.json`.**

```json
{
  "servers": {
    "vitest": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "@djankies/vitest-mcp"]
    }
  }
}
```

This Copilot example is a partial configuration demonstrating the required format. Apply the same conversion to the other five servers and merge them with existing entries.

#### Setup Notes

- Ensure Node.js/npm (`npx`) and the Python tool runner (`uvx`) are available. On Windows, verify that both commands are on `PATH`.
- Serena's `--project .` depends on the process working directory. Confirm that the MCP client starts it from the intended project root.
- Packages using `@latest` or no pinned version may change behavior after updates. Pin tested versions for team or production use.
- The two Chrome DevTools options disable usage statistics and CrUX lookups; they do not disable all network communication.
- Review each external MCP server's publisher, exposed tools, and permissions before enabling it. Verify package names and option compatibility against the upstream documentation when installing.

