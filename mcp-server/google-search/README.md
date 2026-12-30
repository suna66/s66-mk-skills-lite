# google-search MCP server

Google Search Grounding MCP server (stdio) using `google-genai` (Vertex AI or Gemini API) with environment-variable configuration for the model name and API key.

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.11+)
- Dependencies are declared inline via PEP 723 metadata in `google_search_mcp.py` (`mcp>=2.0.0,<3` using `MCPServer`, `google-genai`).

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `GOOGLE_SEARCH_API_KEY` | Yes* | — | Dedicated API key for this MCP server (highest priority) |
| `VERTEX_API_KEY` | Yes* | — | Vertex AI API key (used if `GOOGLE_SEARCH_API_KEY` is not set) |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Optional | — | Fallback API key env vars when neither of the above is set |
| `GOOGLE_SEARCH_MODEL` | No | `gemini-2.5-flash` | Gemini model name used for Google Search Grounding |
| `GOOGLE_SEARCH_VERTEXAI` | No | `true` | Set `false` to use the Gemini Developer API instead of Vertex AI |
| `GOOGLE_SEARCH_TIMEOUT_MS` | No | `30000` | Request timeout in milliseconds (`1000`–`120000`) |

\* At least one API key environment variable must be set. Never hardcode or commit real API keys into repository config files; inject them via your shell or secret manager.

## Run

From the repository root:

```bash
export VERTEX_API_KEY="<your-api-key>"
export GOOGLE_SEARCH_MODEL="gemini-2.5-flash"
uv run --script mcp-server/google-search/google_search_mcp.py
```

## MCP Client Configuration Example

When installed into a project under `.mcp/` via `tools/mcp-gen/generate-mcp.py`:

```json
{
  "mcpServers": {
    "google-search": {
      "command": "uv",
      "args": ["run", "--script", ".mcp/google-search/google_search_mcp.py"],
      "env": {
        "VERTEX_API_KEY": "${VERTEX_API_KEY}",
        "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash"
      }
    }
  }
}
```

## Tools

- `web_search(query, include_sources=True, max_chars=8000)`
  - Queries Google Search via Gemini Grounding (`google_search` tool).
  - Appends grounded `Sources:` links when available (`include_sources=True`).
  - Returns safe error messages without leaking API keys when configuration or upstream API calls fail.

## Unit Tests

Unit tests stub third-party dependencies so they run with the Python standard library alone:

```bash
python3 -m unittest discover -s mcp-server/google-search -p "test_*.py" -v
```
