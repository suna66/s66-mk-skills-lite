# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "mcp>=1.9.0,<2",
#   "ddgs",
#   "httpx",
#   "trafilatura",
#   "cachetools",
#   "rank-bm25",
# ]
# ///
"""Evaluation adapter connecting evaluate.py to web_search_mcp.search_web."""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))

import web_search_mcp  # noqa: E402


def search(query: str, top_k: int) -> dict[str, object]:
    response = web_search_mcp.search_web(query, max_results=top_k, detail="compact")
    if isinstance(response, dict):
        return response
    return {"status": "ok", "results": response}


def fetch(url: str, query: str, max_chars: int, mode: str) -> dict[str, object]:
    text = web_search_mcp.fetch_page_content(url, query=query, max_chars=max_chars, mode=mode)
    return {"content": text}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    action = request.get("action", "search")
    if action == "fetch":
        payload = fetch(
            str(request.get("url", "")),
            str(request.get("query", "")),
            int(request.get("max_chars", 2000)),
            str(request.get("mode", "relevant")),
        )
    else:
        payload = search(str(request["query"]), int(request.get("top_k", 5)))
    print(json.dumps(payload, ensure_ascii=False))
