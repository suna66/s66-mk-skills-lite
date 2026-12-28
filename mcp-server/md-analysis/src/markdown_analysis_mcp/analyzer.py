"""High-level document analysis combining search, references, constraints, and diagrams."""

from __future__ import annotations

import re

from markdown_analysis_mcp.indexer import DocumentIndex
from markdown_analysis_mcp.models import DocumentRecord
from markdown_analysis_mcp.references import collect_references
from markdown_analysis_mcp.search import search_sections
from markdown_analysis_mcp.token_budget import estimate_json_tokens

_VALID_ANALYSIS = {"related_sections", "references", "constraints", "diagrams"}
_CONSTRAINT_RE = re.compile(
    r"(?:必須|禁止|してはならない|ならない|不可|厳守|以内|以上|以下|上限|下限|"
    r"\bmust(?:\s+not)?\b|\bshall(?:\s+not)?\b|\brequired\b|\bforbidden\b|\bprohibited\b)",
    re.IGNORECASE,
)


def extract_constraints(docs: list[DocumentRecord], query: str) -> list[dict[str, object]]:
    """Extract rule-based constraint candidate lines without LLM summarization."""
    q_lower = query.strip().casefold()
    results: list[dict[str, object]] = []
    seen: set[tuple[str, int, str]] = set()
    for doc in docs:
        for line_no, raw_line in enumerate(doc.lines, start=1):
            text = raw_line.strip()
            if not text or not _CONSTRAINT_RE.search(text):
                continue
            key = (doc.file_path, line_no, text)
            if key in seen:
                continue
            seen.add(key)
            results.append(
                {
                    "file": doc.file_path,
                    "line": line_no,
                    "text": text,
                    "detection": "rule_based",
                    "_match": 1 if q_lower and q_lower in text.casefold() else 0,
                }
            )
    # Prioritize lines containing the query term.
    results.sort(key=lambda item: (-int(item["_match"]), str(item["file"]), int(item["line"])))
    for item in results:
        item.pop("_match", None)
    return results


def analyze_documents(
    index: DocumentIndex,
    query: str,
    *,
    paths: list[str] | None = None,
    analysis: list[str] | None = None,
    max_depth: int = 1,
    diagram_detail: str = "compact",
    max_tokens: int = 3000,
) -> dict[str, object]:
    """Run structural analysis across Markdown files within the output token budget."""
    clean_query = query.strip()
    if not clean_query:
        return {"status": "error", "error": "query must not be empty"}
    if diagram_detail not in {"compact", "structure", "source"}:
        return {"status": "error", "error": "diagram_detail must be compact, structure, or source"}

    requested = set(analysis) if analysis else {"related_sections"}
    unknown = requested - _VALID_ANALYSIS
    if unknown:
        return {
            "status": "error",
            "error": f"Unknown analysis items: {', '.join(sorted(unknown))}",
        }

    docs, errors = index.get_documents(paths)
    search_res = search_sections(
        docs,
        clean_query,
        mode=index.config.search.default_mode,
        max_results=min(20, index.config.search.max_results),
        max_tokens=max_tokens,
        output_mode="compact",
    )
    matched_sections = search_res.get("results", []) if search_res.get("status") == "ok" else []

    doc_map = {doc.file_path: doc for doc in docs}
    seed_files = {str(item["file"]) for item in matched_sections if isinstance(item, dict)}
    seed_docs = [doc_map[f] for f in sorted(seed_files) if f in doc_map]

    references_out: list[dict[str, object]] = []
    expanded_docs = list(seed_docs)
    if "references" in requested and seed_docs:
        references_out, visited = collect_references(index, seed_docs, max_depth=max_depth)
        expanded_docs = list(visited.values())

    constraints_out: list[dict[str, object]] = []
    if "constraints" in requested and expanded_docs:
        constraints_out = extract_constraints(expanded_docs, clean_query)

    diagrams_out: list[dict[str, object]] = []
    if "diagrams" in requested:
        source_docs = expanded_docs if expanded_docs else docs
        for doc in source_docs:
            for diag in doc.diagrams:
                diagrams_out.append(diag.to_output(detail=diagram_detail, query=clean_query))

    sections_out: list[dict[str, object]] = []
    if "related_sections" in requested:
        for item in matched_sections:
            if not isinstance(item, dict):
                continue
            sections_out.append(
                {
                    "file": item["file"],
                    "section_id": item["section_id"],
                    "heading": item["heading"],
                    "start_line": item["start_line"],
                    "end_line": item["end_line"],
                    "relevance": item["score"],
                }
            )

    payload: dict[str, object] = {
        "status": "ok",
        "query": clean_query,
        "analysis_level": "structural",
        "summary": {
            "documents_scanned": len(docs),
            "related_sections": len(sections_out),
            "references_found": len(references_out),
            "constraints_found": len(constraints_out),
            "diagrams_found": len(diagrams_out),
        },
        "sections": [],
        "constraints": [],
        "references": [],
        "diagrams": [],
        "truncated": False,
        "next_cursor": None,
    }
    if errors:
        payload["skipped_files"] = errors[:10]

    # Incrementally pack items in priority order within max_tokens.
    truncated = False
    buckets: list[tuple[str, list[dict[str, object]]]] = [
        ("sections", sections_out),
        ("references", references_out),
        ("constraints", constraints_out),
        ("diagrams", diagrams_out),
    ]
    for bucket_name, items in buckets:
        target_list: list[dict[str, object]] = payload[bucket_name]  # type: ignore[assignment]
        for item in items:
            target_list.append(item)
            payload["truncated"] = True
            if estimate_json_tokens(payload) > max_tokens:
                target_list.pop()
                truncated = True
                break
        payload["truncated"] = truncated

    return payload
