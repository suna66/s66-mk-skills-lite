# google-search MCP server

Google Search Grounding MCP server (stdio) using `google-genai` (`vertex_express`, `vertex_adc`, or `gemini_api`).

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.11+)
- Dependencies are declared inline via PEP 723 metadata in `google_search_mcp.py`:
  - `mcp>=2.0.0,<3`
  - `google-genai>=1.56.0,<2`
  - `google-auth>=2,<3`
  - `httpx>=0.28,<1`
  - `pydantic>=2,<3`

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `GOOGLE_SEARCH_BACKEND` | Yes | — | Backend mode: `vertex_express`, `vertex_adc`, or `gemini_api` |
| `GOOGLE_SEARCH_MODEL` | Yes | — | Gemini model ID used for Google Search Grounding |
| `GOOGLE_SEARCH_API_KEY` | For `vertex_express` / `gemini_api` | — | Dedicated API key (no implicit fallback to `VERTEX_API_KEY`, `GEMINI_API_KEY`, or `GOOGLE_API_KEY`) |
| `GOOGLE_CLOUD_PROJECT` | For `vertex_adc` | — | Google Cloud project ID |
| `GOOGLE_CLOUD_LOCATION` | For `vertex_adc` | — | Google Cloud location |
| `GOOGLE_APPLICATION_CREDENTIALS` | Optional (`vertex_adc`) | — | Standard ADC env var pointing to a service account JSON key file (read by `google.auth.default()`, not by `GOOGLE_SEARCH_API_KEY`). Not needed when using `gcloud auth application-default login` |
| `GOOGLE_SEARCH_TIMEOUT_MS` | No | `30000` | Request timeout in milliseconds (`1000`–`120000`) |
| `GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS` | No | `false` | `true` or `false`. Must be `true` on hosts that render Google Search suggestions; when `false`, calls return `HOST_RENDERING_NOT_CONFIGURED` without making external requests |
| `GOOGLE_SEARCH_THINKING_BUDGET` | No | *(model default)* | Optional integer (`-1` for dynamic, `0` to disable thinking on models that support it such as `gemini-2.5-flash`, or `1`–`24576`). Mutually exclusive with `GOOGLE_SEARCH_THINKING_LEVEL` |
| `GOOGLE_SEARCH_THINKING_LEVEL` | No | *(model default)* | Optional thinking level (`minimal`, `low`, `medium`, `high`) for models that use discrete levels (e.g., Gemini 3+). Mutually exclusive with `GOOGLE_SEARCH_THINKING_BUDGET` |

> **Latency & token tip:** Grounded search answers are capped at 1,024 output tokens. On thinking-enabled models, setting `GOOGLE_SEARCH_THINKING_BUDGET="0"` (for `gemini-2.5-flash`) or `GOOGLE_SEARCH_THINKING_LEVEL="minimal"` / `"low"` (for Gemini 3+) reduces latency and prevents thinking tokens from triggering `MAX_TOKENS` (`incomplete`).

Never hardcode or commit real API keys into repository config files; inject them via your shell or secret manager.

## Run

From the repository root (example using `vertex_express`):

```bash
export GOOGLE_SEARCH_BACKEND="vertex_express"
export GOOGLE_SEARCH_API_KEY="<your-api-key>"
export GOOGLE_SEARCH_MODEL="gemini-2.5-flash"
export GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS="true"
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
        "GOOGLE_SEARCH_BACKEND": "vertex_express",
        "GOOGLE_SEARCH_API_KEY": "${GOOGLE_SEARCH_API_KEY}",
        "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash",
        "GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS": "true"
      }
    }
  }
}
```

Example using `vertex_adc` with a service account JSON key file (`GOOGLE_APPLICATION_CREDENTIALS` can be omitted when using `gcloud auth application-default login`):

```json
{
  "mcpServers": {
    "google-search": {
      "command": "uv",
      "args": ["run", "--script", ".mcp/google-search/google_search_mcp.py"],
      "env": {
        "GOOGLE_SEARCH_BACKEND": "vertex_adc",
        "GOOGLE_CLOUD_PROJECT": "${GOOGLE_CLOUD_PROJECT}",
        "GOOGLE_CLOUD_LOCATION": "${GOOGLE_CLOUD_LOCATION}",
        "GOOGLE_APPLICATION_CREDENTIALS": "${GOOGLE_APPLICATION_CREDENTIALS}",
        "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash",
        "GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS": "true"
      }
    }
  }
}
```

## Tools

- `web_search(query)`
  - Input: `query` (string, 1–2000 characters; strict schema, extra fields forbidden; whitespace-only rejected).
  - Output:
    - `content` (text): concise answer with inline citation markers (`[1]`) and a `Sources:` list (no repeated JSON citation segments). When UTF-8 segment positions cannot be verified, markers are omitted rather than guessed. For non-`ok` statuses, returns a short status message.
    - `structured_content`:
      - `status`: `"ok"`, `"no_grounding"`, `"incomplete"`, `"blocked"`, or `"no_answer"`
      - `answer`: grounded answer text (only set when `status` is `"ok"`, not truncated post-generation)
      - `sources`: deduplicated list of `{ id, title, uri }` (`http`/`https` URLs only)
      - `citations`: list of `{ segment, source_ids }` matching segments present in `answer`
  - Diagnostic logs record `finish_reason`, `search_query_count`, `support_count`, `accepted_citation_count`, `unplaced_support_count`, and `grounding_detail` (for `no_grounding`: `no_queries_or_supports_observed`, `queries_without_supports`, or `no_support_accepted`).
  - `status: "ok"` means the answer contains at least one valid citation; it does not guarantee every claim is correct.
  - When returned by the API, Google Search suggestions HTML is placed only in `_meta["google-search/searchSuggestionsHtml"]`.
  - Concurrency is limited to 2 simultaneous requests (additional calls immediately fail with `BUSY`).
  - Only retryable HTTP statuses (`429`, `500`, `502`, `503`, `504`) are retried once within the single request timeout budget.
  - Errors return safe codes without leaking secrets (`UNKNOWN_TOOL`, `INVALID_QUERY`, `HOST_RENDERING_NOT_CONFIGURED`, `BUSY`, `TIMEOUT`, `RATE_LIMITED`, `AUTH_FAILED`, `MODEL_NOT_FOUND`, `INVALID_REQUEST`, `UPSTREAM_ERROR`, `TRANSPORT_ERROR`, `SEARCH_FAILED`).

## Unit Tests

Unit tests stub third-party dependencies so they run with the Python standard library alone:

```bash
python3 -m unittest discover -s mcp-server/google-search -p "test_*.py" -v
```
