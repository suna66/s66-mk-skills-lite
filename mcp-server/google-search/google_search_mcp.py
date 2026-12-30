# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "mcp>=2.0.0,<3",
#   "google-genai>=1.0.0,<2",
# ]
# ///
"""Google Search Grounding MCP server (stdio) powered by google-genai."""

from __future__ import annotations

import logging
import os
import re
import threading
import warnings
from dataclasses import dataclass

from google import genai
from google.genai import types
from mcp.server import MCPServer

DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_TIMEOUT_MS = 30_000
MAX_TIMEOUT_MS = 120_000
MIN_TIMEOUT_MS = 1_000
MAX_QUERY_CHARS = 2_000

_API_KEY_ENV_VARS = (
    "GOOGLE_SEARCH_API_KEY",
    "VERTEX_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
)
_MODEL_ENV_VAR = "GOOGLE_SEARCH_MODEL"
_VERTEXAI_ENV_VAR = "GOOGLE_SEARCH_VERTEXAI"
_TIMEOUT_MS_ENV_VAR = "GOOGLE_SEARCH_TIMEOUT_MS"

_TRUNCATED_SUFFIX = "\n[Content truncated]"

mcp = MCPServer("google-search")

_CLIENT_LOCK = threading.RLock()
_CACHED_CLIENT_KEY: tuple[bool, str, int] | None = None
_CACHED_CLIENT: object | None = None


@dataclass(frozen=True)
class SearchConfig:
    api_key: str
    model: str
    vertexai: bool
    timeout_ms: int


def _parse_bool_env(raw: str | None, *, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"Invalid {_VERTEXAI_ENV_VAR} value (expected true/false)"
    )


def _parse_timeout_ms(raw: str | None) -> int:
    if raw is None or not raw.strip():
        return DEFAULT_TIMEOUT_MS
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid {_TIMEOUT_MS_ENV_VAR}: must be an integer (ms)") from exc
    return max(MIN_TIMEOUT_MS, min(value, MAX_TIMEOUT_MS))


def load_config() -> SearchConfig:
    """Resolve API key, model name, Vertex AI flag, and timeout from environment variables."""
    api_key = ""
    for env_name in _API_KEY_ENV_VARS:
        candidate = os.getenv(env_name, "").strip()
        if candidate:
            api_key = candidate
            break
    if not api_key:
        raise ValueError(
            "API key is not configured. Set GOOGLE_SEARCH_API_KEY or VERTEX_API_KEY "
            "(fallback: GEMINI_API_KEY, GOOGLE_API_KEY)."
        )

    model = os.getenv(_MODEL_ENV_VAR, "").strip() or DEFAULT_MODEL
    vertexai = _parse_bool_env(os.getenv(_VERTEXAI_ENV_VAR), default=True)
    timeout_ms = _parse_timeout_ms(os.getenv(_TIMEOUT_MS_ENV_VAR))
    return SearchConfig(
        api_key=api_key,
        model=model,
        vertexai=vertexai,
        timeout_ms=timeout_ms,
    )


def _get_client(config: SearchConfig) -> object:
    """Return a cached google-genai Client matching the current configuration."""
    global _CACHED_CLIENT, _CACHED_CLIENT_KEY
    key = (config.vertexai, config.api_key, config.timeout_ms)
    with _CLIENT_LOCK:
        if _CACHED_CLIENT is not None and _CACHED_CLIENT_KEY == key:
            return _CACHED_CLIENT
        kwargs: dict[str, object] = {
            "vertexai": config.vertexai,
            "api_key": config.api_key,
        }
        http_options_cls = getattr(types, "HttpOptions", None)
        if http_options_cls is not None:
            kwargs["http_options"] = http_options_cls(timeout=config.timeout_ms)
        client = genai.Client(**kwargs)
        _CACHED_CLIENT = client
        _CACHED_CLIENT_KEY = key
        return client


def _clean_query(query: object) -> str:
    return re.sub(r"\s+", " ", str(query or "")).strip()


def _extract_grounding_sources(response: object) -> list[tuple[str, str]]:
    """Extract deduplicated (title, uri) pairs from Google Search grounding metadata."""
    candidates = getattr(response, "candidates", None) or []
    sources: list[tuple[str, str]] = []
    seen_uris: set[str] = set()
    for candidate in candidates:
        metadata = getattr(candidate, "grounding_metadata", None)
        chunks = getattr(metadata, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            if web is None:
                continue
            uri = str(getattr(web, "uri", "") or "").strip()
            if not uri or uri in seen_uris:
                continue
            seen_uris.add(uri)
            title = _clean_query(getattr(web, "title", "") or uri)
            sources.append((title, uri))
    return sources


def _format_error(exc: Exception) -> str:
    """Return a safe error message without leaking API keys or internal headers."""
    if isinstance(exc, ValueError):
        return f"Error: {exc}"
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code is not None:
        return f"Error: Google Search request failed (HTTP {status_code}: {type(exc).__name__})."
    return f"Error: Google Search request failed ({type(exc).__name__})."


def _silence_noisy_loggers() -> None:
    """Prevent verbose SDK logs/warnings from polluting MCP stdio."""
    warnings.filterwarnings("ignore", module=r"^(google|httpx|httpcore|urllib3)(\.|$)")
    for logger_name in ("google", "google_genai", "httpx", "httpcore", "urllib3"):
        logging.getLogger(logger_name).setLevel(logging.ERROR)


@mcp.tool()
def web_search(
    query: str,
    include_sources: bool = True,
    max_chars: int = 8000,
) -> str:
    """Google検索によるグラウンディングを使って最新情報を検索します。

    Args:
        query: Search query string.
        include_sources: Append grounded source links when returned by Google Search.
        max_chars: Maximum output length in characters (200..20000).
    """
    cleaned = _clean_query(query)
    if not cleaned:
        return "Error: query must not be empty."
    if len(cleaned) > MAX_QUERY_CHARS:
        return f"Error: query must be at most {MAX_QUERY_CHARS} characters."
    if isinstance(max_chars, bool):
        return "Error: max_chars must be an integer."
    try:
        limit = max(200, min(int(max_chars), 20_000))
    except (ValueError, TypeError):
        return "Error: max_chars must be an integer."

    try:
        config = load_config()
        client = _get_client(config)
        response = client.models.generate_content(  # type: ignore[attr-defined]
            model=config.model,
            contents=cleaned,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())]
            ),
        )
    except Exception as exc:
        logging.warning("Google Search request failed: %s", type(exc).__name__)
        return _format_error(exc)

    text = str(getattr(response, "text", None) or "").strip()
    if not text:
        return "検索結果を取得できませんでした。"

    if include_sources:
        sources = _extract_grounding_sources(response)
        if sources:
            lines = ["", "", "Sources:"]
            for title, uri in sources[:10]:
                lines.append(f"- [{title}]({uri})")
            text = text + "\n".join(lines)

    if len(text) > limit:
        return text[: max(1, limit - len(_TRUNCATED_SUFFIX))] + _TRUNCATED_SUFFIX
    return text


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    _silence_noisy_loggers()
    mcp.run()
