# mcp-gen

Copies local MCP server bundles from `mcp-server/` into `<output>/.mcp/` and generates/updates MCP configuration files for **GitHub Copilot CLI** (`.github/mcp.json`), **VS Code** (`.vscode/mcp.json`), and **Google Antigravity CLI** (`.agents/mcp_config.json`). Follows the same safety model as `tools/rule-gen`: Python 3.11+, `uv`, and zero third-party dependencies.

## Layout

```text
git-root/
├── mcp-server/
│   ├── md-analysis/
│   └── web-search/
└── tools/mcp-gen/
    ├── generate-mcp.py
    ├── pyproject.toml
    ├── README.md
    └── tests/
        └── test_generate_mcp.py
```

## Usage

From the repository root:

```bash
# List available MCP server bundles
uv run --project tools/mcp-gen tools/mcp-gen/generate-mcp.py --list

# Copy all MCP servers to .mcp/ and generate Copilot CLI, VS Code, and Antigravity CLI configs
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
2. **GitHub Copilot CLI**: `<output>/.github/mcp.json` (`mcpServers` key, `"type": "stdio"`, `"tools": ["*"]`)
3. **VS Code (Copilot Chat)**: `<output>/.vscode/mcp.json` (`servers` key, `"type": "stdio"`)
4. **Google Antigravity CLI**: `<output>/.agents/mcp_config.json` (`mcpServers` key)

Existing unrelated entries inside all three configuration files are preserved when updating.

### Target Project `.gitignore` Note

When `uv` launches `.mcp/md-analysis/`, it creates `.mcp/md-analysis/.venv/` and `.mcp/md-analysis/uv.lock` on first run. In target projects, add `.mcp/` (if generated locally) or `.mcp/*/.venv/` (if committing `.mcp/`) to `.gitignore`.

### Example: `.github/mcp.json` (GitHub Copilot CLI)

```json
{
    "mcpServers": {
        "md-analysis": {
            "type": "stdio",
            "command": "uv",
            "args": [
                "run",
                "--project",
                ".mcp/md-analysis",
                "markdown-analysis-mcp",
                "--root",
                ".",
                "--config",
                ".mcp/md-analysis/config.yaml"
            ],
            "tools": ["*"]
        },
        "web-search": {
            "type": "stdio",
            "command": "uv",
            "args": ["run", "--script", ".mcp/web-search/web_search_mcp.py"],
            "tools": ["*"]
        }
    }
}
```

### Example: `.vscode/mcp.json` (VS Code)

```json
{
    "servers": {
        "md-analysis": {
            "type": "stdio",
            "command": "uv",
            "args": [
                "run",
                "--project",
                ".mcp/md-analysis",
                "markdown-analysis-mcp",
                "--root",
                ".",
                "--config",
                ".mcp/md-analysis/config.yaml"
            ]
        },
        "web-search": {
            "type": "stdio",
            "command": "uv",
            "args": ["run", "--script", ".mcp/web-search/web_search_mcp.py"]
        }
    }
}
```

### Example: `.agents/mcp_config.json` (Google Antigravity CLI)

```json
{
    "mcpServers": {
        "md-analysis": {
            "command": "uv",
            "args": [
                "run",
                "--project",
                ".mcp/md-analysis",
                "markdown-analysis-mcp",
                "--root",
                ".",
                "--config",
                ".mcp/md-analysis/config.yaml"
            ]
        },
        "web-search": {
            "command": "uv",
            "args": ["run", "--script", ".mcp/web-search/web_search_mcp.py"]
        }
    }
}
```

## Behavior & Safety

- Excludes development/test/cache artifacts: `__pycache__/`, `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `tests/`, `evaluation/`, `*.egg-info/`, `*.pyc`, `*.pyo`, `test_*.py`, `*_test.py`, `.DS_Store`, `Thumbs.db`, and design draft `md-analysis.md`.
- Reads optional `[tool.mcp-gen]` metadata (`script`, `extra-args`) from a bundle's `pyproject.toml` rather than hardcoding bundle names.
- Identical destination files are left untouched; differing files are overwritten.
- Extra files already present in the destination are not deleted.
- Refuses symlinked or reparse-point source/destination paths.
- Refuses destinations that overlap or contain the source `mcp-server/` directory, or target the project root directly (`--target-dir .`).
- Validates all planned paths before writing; replaces each file atomically via a temporary file with standard `0644` permissions on POSIX.

## Unit Tests

```bash
python3 -m unittest discover -s tools/mcp-gen/tests -p "test_*.py" -v
```

### Appendix: Recommended MCP Configuration

The following optional external MCP servers complement the `md-analysis` and `web-search` bundles distributed by `mcp-gen`. **These are recommendations only; they do not extend the generation scope of `generate-mcp.py`.** Merge them into existing configuration files. As described above, `mcp-gen` preserves unrelated existing entries.

| MCP             | Purpose                                                     |
| --------------- | ----------------------------------------------------------- |
| drawio          | Create and edit diagrams                                    |
| serena          | Analyze source-code structure and assist with edits         |
| vitest          | Run frontend unit tests and analyze results                 |
| playwright      | Automate browser interactions and UI/E2E tests              |
| context7        | Retrieve library documentation                              |
| chrome-devtools | Debug browsers and analyze network activity and performance |
| markitdown      | Convert various file formats—such as PDF, Word, Excel.      |

#### Google Antigravity CLI (`.agents/mcp_config.json`) & Copilot CLI (`.github/mcp.json`)

This example contains **only the six optional servers**. Merge the entries under `mcpServers` without removing the existing `md-analysis` and `web-search` entries. (For Copilot CLI `.github/mcp.json`, also include `"type": "stdio"` and `"tools": ["*"]` on each server entry.)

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
                "--from",
                "serena-agent",
                "serena",
                "start-mcp-server",
                "--context",
                "ide",
                "--enable-web-dashboard=false",
                "--agent-interface",
                "REPL",
                "--project",
                "."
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
                "-y",
                "chrome-devtools-mcp@latest",
                "--no-usage-statistics",
                "--no-performance-crux"
            ],
            "env": {}
        },
        "markitdown": {
            "command": "uvx",
            "args": ["markitdown-mcp"]
        }
    }
}
```

#### VS Code (`.vscode/mcp.json`)

VS Code uses the top-level `servers` key and requires `"type": "stdio"` for each server. Keep the `command`, `args`, and `env` values shown above. **Do not paste the `mcpServers` object directly into `.vscode/mcp.json`.**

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

This VS Code example is a partial configuration demonstrating the required format. Apply the same conversion to the other five servers and merge them with existing entries.

#### Setup Notes

- Ensure Node.js/npm (`npx`) and the Python tool runner (`uvx`) are available. On Windows, verify that both commands are on `PATH`.
- Serena's `--project .` depends on the process working directory. Confirm that the MCP client starts it from the intended project root.
- Packages using `@latest` or no pinned version may change behavior after updates. Pin tested versions for team or production use.
- The two Chrome DevTools options disable usage statistics and CrUX lookups; they do not disable all network communication.
- Review each external MCP server's publisher, exposed tools, and permissions before enabling it. Verify package names and option compatibility against the upstream documentation when installing.
