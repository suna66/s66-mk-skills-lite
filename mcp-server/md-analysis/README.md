# markdown-analysis-mcp

Read-only MCP stdio server for searching, parsing, and analyzing Markdown specifications (`.md` / basic `.mdx`) and embedded Mermaid / PlantUML diagrams without loading full documents into the LLM context.

## Features

- **`search_docs`**: Cross-document search across headings, body text, file names, requirement IDs, and diagram elements (`exact` / `keyword` / `hybrid` BM25). Supports pagination and token budgets.
- **`get_section`**: Extracts exact Markdown section content by `section_id` bound to the document's SHA-256 hash. Detects stale IDs after file edits and splits long sections at paragraph/block boundaries.
- **`analyze_docs`**: Combines candidate search, section ranking, Markdown link / requirement ID reference traversal, rule-based constraint extraction, and Mermaid / PlantUML diagram analysis.
- **Diagrams (v0.2 subset)**:
  - Mermaid: `flowchart` / `graph`, `sequenceDiagram`, `classDiagram`
  - PlantUML: sequence diagrams, class diagrams
  - Unsupported diagram types return `parse_status: "unsupported"` (never guessed), with `source` retrieval available.
  - PlantUML `!include` and preprocessor directives are never expanded.
- **Security**:
  - Read-only file access confined to the configured `project.root` (blocks absolute paths, `..` traversal, and symlinks escaping the root).
  - Default excludes: `.git/**`, `node_modules/**`, `.venv/**`, `**/.env*`.
  - No network access, no arbitrary command execution, no file mutation.

## Installation & Run

```bash
cd mcp/md-analysis
uv run --with-editable . markdown-analysis-mcp --root /path/to/project --config config.yaml
```

Environment variables (can override defaults when CLI flags are omitted):

- `MD_ANALYSIS_ROOT`: Project root directory (explicitly fixed at startup)
- `MD_ANALYSIS_CONFIG`: Path to `config.yaml`

## MCP Client Configuration Example

```json
{
  "mcpServers": {
    "md-analysis": {
      "command": "uv",
      "args": [
        "run",
        "--project",
        "mcp/md-analysis",
        "markdown-analysis-mcp",
        "--root",
        "."
      ]
    }
  }
}
```

## Unit Tests

Core modules fall back cleanly to Python standard library implementations when optional packages are absent:

```bash
PYTHONPATH=mcp/md-analysis/src python -m unittest discover -s mcp/md-analysis/tests -p "test_*.py" -v
```

## Notes

- Section IDs include the document hash prefix so edits invalidate stale IDs; re-run `search_docs` when `status: "stale_section_id"` is returned.
- Token counts use `tiktoken` (`cl100k_base`) when installed and a deterministic character-based estimate otherwise.
