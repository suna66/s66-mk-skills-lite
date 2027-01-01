"""Unit tests for google_search_mcp.py using standard-library stubs."""

from __future__ import annotations

import asyncio
from enum import Enum
import importlib.util
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


def _load_module() -> types.ModuleType:
    """Load google_search_mcp.py with lightweight stdlib stubs."""
    stubs: dict[str, types.ModuleType] = {}

    google_mod = types.ModuleType("google")
    auth_mod = types.ModuleType("google.auth")
    auth_mod.default = lambda scopes=None: ("fake-credentials", "fake-project")
    google_mod.auth = auth_mod

    genai_mod = types.ModuleType("google.genai")
    errors_mod = types.ModuleType("google.genai.errors")
    types_mod = types.ModuleType("google.genai.types")

    class _APIError(Exception):
        def __init__(self, code: int | None, message: str = "") -> None:
            super().__init__(message)
            self.code = code

    errors_mod.APIError = _APIError

    class _FinishReason(str, Enum):
        STOP = "STOP"
        MAX_TOKENS = "MAX_TOKENS"
        SAFETY = "SAFETY"
        RECITATION = "RECITATION"
        BLOCKLIST = "BLOCKLIST"
        PROHIBITED_CONTENT = "PROHIBITED_CONTENT"
        SPII = "SPII"
        OTHER = "OTHER"

    class _GoogleSearch:
        pass

    class _Tool:
        def __init__(self, google_search=None) -> None:
            self.google_search = google_search

    class _GenerateContentConfig:
        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class _ThinkingConfig:
        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class _HttpRetryOptions:
        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class _HttpOptions:
        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    types_mod.FinishReason = _FinishReason
    types_mod.GoogleSearch = _GoogleSearch
    types_mod.Tool = _Tool
    types_mod.GenerateContentConfig = _GenerateContentConfig
    types_mod.ThinkingConfig = _ThinkingConfig
    types_mod.HttpRetryOptions = _HttpRetryOptions
    types_mod.HttpOptions = _HttpOptions
    types_mod.GenerateContentResponse = object

    class _DummyClient:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.models = types.SimpleNamespace(generate_content=lambda **kw: None)

    genai_mod.Client = _DummyClient
    genai_mod.errors = errors_mod
    genai_mod.types = types_mod
    google_mod.genai = genai_mod

    httpx_mod = types.ModuleType("httpx")

    class _TimeoutException(Exception):
        pass

    class _TransportError(Exception):
        pass

    httpx_mod.TimeoutException = _TimeoutException
    httpx_mod.TransportError = _TransportError

    mcp_mod = types.ModuleType("mcp")
    mcp_srv = types.ModuleType("mcp.server")
    mcp_stdio = types.ModuleType("mcp.server.stdio")
    mcp_types = types.ModuleType("mcp.types")

    class _Server:
        def __init__(self, name: str, on_list_tools=None, on_call_tool=None) -> None:
            self.name = name
            self.on_list_tools = on_list_tools
            self.on_call_tool = on_call_tool

        def create_initialization_options(self) -> dict[str, str]:
            return {"name": self.name}

        async def run(self, reader, writer, options) -> None:
            return None

    mcp_srv.Server = _Server
    mcp_stdio.stdio_server = lambda: None

    class _SimpleModel:
        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    mcp_types.CallToolRequestParams = _SimpleModel
    mcp_types.CallToolResult = _SimpleModel
    mcp_types.ListToolsResult = _SimpleModel
    mcp_types.TextContent = _SimpleModel
    mcp_types.Tool = _SimpleModel

    pydantic_mod = types.ModuleType("pydantic")

    class _ValidationError(ValueError):
        pass

    class _FieldInfo:
        def __init__(self, default=..., default_factory=None, **kwargs) -> None:
            self.default = default
            self.default_factory = default_factory
            self.meta = kwargs

    def _field(default=..., *, default_factory=None, **kwargs) -> _FieldInfo:
        return _FieldInfo(default=default, default_factory=default_factory, **kwargs)

    class _BaseModel:
        def __init__(self, **kwargs) -> None:
            cls = type(self)
            for name in cls.__annotations__:
                if name in kwargs:
                    setattr(self, name, kwargs[name])
                elif hasattr(cls, name):
                    attr = getattr(cls, name)
                    if isinstance(attr, _FieldInfo):
                        if attr.default_factory is not None:
                            setattr(self, name, attr.default_factory())
                        elif attr.default is not ...:
                            setattr(self, name, attr.default)
                    else:
                        setattr(self, name, attr)
                else:
                    setattr(self, name, None)

        @classmethod
        def model_validate(cls, data):
            if not isinstance(data, dict):
                raise _ValidationError("Expected dict")
            config = getattr(cls, "model_config", {})
            allowed = set(cls.__annotations__)
            if config.get("extra") == "forbid" and set(data) - allowed:
                raise _ValidationError("Extra fields are forbidden")
            for name in cls.__annotations__:
                if name not in data:
                    raise _ValidationError(f"Missing field: {name}")
                value = data[name]
                if name == "query":
                    if not isinstance(value, str):
                        raise _ValidationError("query must be a string")
                    info = getattr(cls, name, None)
                    min_len = info.meta.get("min_length", 0) if isinstance(info, _FieldInfo) else 0
                    max_len = info.meta.get("max_length") if isinstance(info, _FieldInfo) else None
                    if len(value) < min_len or (max_len is not None and len(value) > max_len):
                        raise _ValidationError("query length out of bounds")
            return cls(**data)

        @classmethod
        def model_json_schema(cls) -> dict[str, object]:
            return {"type": "object", "title": cls.__name__}

        def _to_plain(self, value):
            if isinstance(value, _BaseModel):
                return value.model_dump()
            if isinstance(value, list):
                return [self._to_plain(item) for item in value]
            return value

        def model_dump(self, mode: str | None = None) -> dict[str, object]:
            return {
                name: self._to_plain(getattr(self, name))
                for name in type(self).__annotations__
            }

        def model_dump_json(self) -> str:
            return json.dumps(self.model_dump(), ensure_ascii=False)

    pydantic_mod.BaseModel = _BaseModel
    pydantic_mod.ConfigDict = lambda **kwargs: dict(kwargs)
    pydantic_mod.Field = _field
    pydantic_mod.ValidationError = _ValidationError

    stubs["google"] = google_mod
    stubs["google.auth"] = auth_mod
    stubs["google.genai"] = genai_mod
    stubs["google.genai.errors"] = errors_mod
    stubs["google.genai.types"] = types_mod
    stubs["httpx"] = httpx_mod
    stubs["mcp"] = mcp_mod
    stubs["mcp.server"] = mcp_srv
    stubs["mcp.server.stdio"] = mcp_stdio
    stubs["mcp.types"] = mcp_types
    stubs["pydantic"] = pydantic_mod

    previous = {name: sys.modules.get(name) for name in stubs}
    try:
        sys.modules.update(stubs)
        target = Path(__file__).resolve().parent / "google_search_mcp.py"
        spec = importlib.util.spec_from_file_location("google_search_mcp_under_test", target)
        if spec is None or spec.loader is None:
            raise RuntimeError("Failed to create module spec")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for name, old in previous.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


MOD = _load_module()


def _make_response(
    *,
    text: str = "Grounded answer.",
    finish_reason=None,
    chunks=None,
    supports=None,
    web_search_queries=None,
    rendered_content: str | None = None,
    candidates=None,
    block_reason: str | None = None,
    parts=None,
):
    if candidates is None:
        entry_point = (
            types.SimpleNamespace(rendered_content=rendered_content)
            if rendered_content is not None
            else None
        )
        metadata = types.SimpleNamespace(
            grounding_chunks=chunks if chunks is not None else [],
            grounding_supports=supports if supports is not None else [],
            web_search_queries=web_search_queries if web_search_queries is not None else [],
            search_entry_point=entry_point,
        )
        content_parts = (
            parts
            if parts is not None
            else [types.SimpleNamespace(text=text, thought=False)]
        )
        candidates = [
            types.SimpleNamespace(
                finish_reason=finish_reason,
                grounding_metadata=metadata,
                content=types.SimpleNamespace(parts=content_parts),
            )
        ]
    prompt_feedback = (
        types.SimpleNamespace(block_reason=block_reason)
        if block_reason is not None
        else None
    )
    usage_metadata = types.SimpleNamespace(
        prompt_token_count=10,
        candidates_token_count=20,
        thoughts_token_count=0,
    )
    return types.SimpleNamespace(
        text=text,
        candidates=candidates,
        prompt_feedback=prompt_feedback,
        usage_metadata=usage_metadata,
    )


def _segment(
    text: str,
    *,
    part_index: int | None = None,
    start_index: int | None = None,
    end_index: int | None = None,
):
    return types.SimpleNamespace(
        text=text,
        part_index=part_index,
        start_index=start_index,
        end_index=end_index,
    )


def _grounded_response(
    *,
    text: str = "Python 3.13 is available.",
    rendered_content: str | None = "<div>Google Search suggestions</div>",
):
    chunks = [
        types.SimpleNamespace(
            web=types.SimpleNamespace(
                title="Python Docs", uri="https://docs.python.org/3/"
            )
        ),
        types.SimpleNamespace(
            web=types.SimpleNamespace(
                title="Duplicate Title", uri="https://docs.python.org/3/"
            )
        ),
        types.SimpleNamespace(
            web=types.SimpleNamespace(
                title="Invalid URI", uri="javascript:alert(1)"
            )
        ),
    ]
    supports = [
        types.SimpleNamespace(
            segment=_segment(
                "Python 3.13 is available.",
                part_index=0,
                start_index=0,
                end_index=len("Python 3.13 is available.".encode("utf-8")),
            ),
            grounding_chunk_indices=[0, 1, 2, 99],
        ),
        types.SimpleNamespace(
            segment=_segment("Text not in answer."),
            grounding_chunk_indices=[0],
        ),
    ]
    return _make_response(
        text=text,
        finish_reason=MOD.types.FinishReason.STOP,
        chunks=chunks,
        supports=supports,
        web_search_queries=["latest python version"],
        rendered_content=rendered_content,
    )


def _make_config(
    *,
    host_renders_suggestions: bool = True,
    timeout_ms: int = 30_000,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
):
    return MOD.SearchConfig(
        backend="vertex_express",
        model="gemini-2.5-flash",
        timeout_ms=timeout_ms,
        host_renders_suggestions=host_renders_suggestions,
        api_key="SUPER_SECRET_API_KEY",
        thinking_budget=thinking_budget,
        thinking_level=thinking_level,
    )


class ConfigTests(unittest.TestCase):
    def test_load_config_backends_and_no_implicit_key_fallback(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "GOOGLE_SEARCH_BACKEND": "vertex_express",
                "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash",
                "GOOGLE_SEARCH_API_KEY": "dedicated-key",
            },
            clear=True,
        ):
            cfg = MOD.load_config()
            self.assertEqual(cfg.backend, "vertex_express")
            self.assertEqual(cfg.model, "gemini-2.5-flash")
            self.assertEqual(cfg.api_key, "dedicated-key")
            self.assertEqual(cfg.timeout_ms, 30_000)
            self.assertFalse(cfg.host_renders_suggestions)
            self.assertNotIn("dedicated-key", repr(cfg))

        # Legacy fallback keys must NOT be accepted implicitly.
        for legacy_key in ("VERTEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
            with mock.patch.dict(
                os.environ,
                {
                    "GOOGLE_SEARCH_BACKEND": "gemini_api",
                    "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash",
                    legacy_key: "legacy-secret",
                },
                clear=True,
            ):
                with self.assertRaisesRegex(MOD.ConfigError, "GOOGLE_SEARCH_API_KEY"):
                    MOD.load_config()

        with mock.patch.dict(
            os.environ,
            {
                "GOOGLE_SEARCH_BACKEND": "vertex_adc",
                "GOOGLE_SEARCH_MODEL": "gemini-2.5-pro",
                "GOOGLE_CLOUD_PROJECT": "my-project",
                "GOOGLE_CLOUD_LOCATION": "global",
                "GOOGLE_SEARCH_TIMEOUT_MS": "45000",
                "GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS": "true",
            },
            clear=True,
        ):
            cfg = MOD.load_config()
            self.assertEqual(cfg.backend, "vertex_adc")
            self.assertEqual(cfg.api_key, "")
            self.assertEqual(cfg.project, "my-project")
            self.assertEqual(cfg.location, "global")
            self.assertEqual(cfg.timeout_ms, 45_000)
            self.assertTrue(cfg.host_renders_suggestions)

    def test_load_config_validation_errors(self) -> None:
        cases = [
            (
                {"GOOGLE_SEARCH_BACKEND": "invalid", "GOOGLE_SEARCH_MODEL": "m"},
                "GOOGLE_SEARCH_BACKEND",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_TIMEOUT_MS": "abc",
                },
                "integer",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_TIMEOUT_MS": "500",
                },
                "1000 and 120000",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_HOST_RENDERS_SUGGESTIONS": "maybe",
                },
                "true or false",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_adc",
                    "GOOGLE_SEARCH_MODEL": "m",
                },
                "GOOGLE_CLOUD_PROJECT",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_THINKING_BUDGET": "abc",
                },
                "integer",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_THINKING_BUDGET": "-2",
                },
                "between -1 and",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_THINKING_LEVEL": "ultra",
                },
                "minimal, low, medium, or high",
            ),
            (
                {
                    "GOOGLE_SEARCH_BACKEND": "vertex_express",
                    "GOOGLE_SEARCH_MODEL": "m",
                    "GOOGLE_SEARCH_API_KEY": "k",
                    "GOOGLE_SEARCH_THINKING_BUDGET": "0",
                    "GOOGLE_SEARCH_THINKING_LEVEL": "low",
                },
                "only one of",
            ),
        ]
        for env, pattern in cases:
            with self.subTest(env=env):
                with mock.patch.dict(os.environ, env, clear=True):
                    with self.assertRaisesRegex(MOD.ConfigError, pattern):
                        MOD.load_config()

    def test_load_config_thinking_options(self) -> None:
        base_env = {
            "GOOGLE_SEARCH_BACKEND": "vertex_express",
            "GOOGLE_SEARCH_MODEL": "gemini-2.5-flash",
            "GOOGLE_SEARCH_API_KEY": "k",
        }
        with mock.patch.dict(os.environ, base_env, clear=True):
            cfg = MOD.load_config()
            self.assertIsNone(cfg.thinking_budget)
            self.assertIsNone(cfg.thinking_level)

        with mock.patch.dict(
            os.environ, {**base_env, "GOOGLE_SEARCH_THINKING_BUDGET": "0"}, clear=True
        ):
            cfg = MOD.load_config()
            self.assertEqual(cfg.thinking_budget, 0)
            self.assertIsNone(cfg.thinking_level)

        with mock.patch.dict(
            os.environ, {**base_env, "GOOGLE_SEARCH_THINKING_LEVEL": "MINIMAL"}, clear=True
        ):
            cfg = MOD.load_config()
            self.assertIsNone(cfg.thinking_budget)
            self.assertEqual(cfg.thinking_level, "minimal")

    def test_create_client_disables_sdk_retries(self) -> None:
        recorded: list[dict[str, object]] = []

        def _fake_client(**kwargs):
            recorded.append(kwargs)
            return object()

        with mock.patch.object(MOD.genai, "Client", _fake_client):
            MOD.create_client(_make_config())
            MOD.create_client(
                MOD.SearchConfig(
                    backend="vertex_adc",
                    model="m",
                    timeout_ms=10_000,
                    host_renders_suggestions=True,
                    project="p",
                    location="global",
                )
            )

        self.assertEqual(recorded[0]["vertexai"], True)
        self.assertEqual(recorded[0]["api_key"], "SUPER_SECRET_API_KEY")
        self.assertEqual(recorded[0]["http_options"].retry_options.attempts, 1)
        self.assertEqual(recorded[1]["vertexai"], True)
        self.assertEqual(recorded[1]["project"], "p")
        self.assertEqual(recorded[1]["location"], "global")
        self.assertEqual(recorded[1]["credentials"], "fake-credentials")


class ExtractResultTests(unittest.TestCase):
    def test_valid_web_uri(self) -> None:
        self.assertTrue(MOD.valid_web_uri("https://example.com/path?a=1"))
        self.assertTrue(MOD.valid_web_uri("http://example.com"))
        for bad in (
            "",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "https://user:pass@example.com",
            "https://example.com/has space",
            "https://example.com/\nnewline",
            "https:///no-host",
        ):
            with self.subTest(uri=bad):
                self.assertFalse(MOD.valid_web_uri(bad))

    def test_extract_result_ok_deduplicates_and_filters_invalid_citations(self) -> None:
        result, suggestions, diagnostics, markers = MOD.extract_result(
            _grounded_response()
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.answer, "Python 3.13 is available.")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].id, 1)
        self.assertEqual(result.sources[0].title, "Python Docs")
        self.assertEqual(result.sources[0].uri, "https://docs.python.org/3/")
        self.assertEqual(len(result.citations), 1)
        self.assertEqual(result.citations[0].segment, "Python 3.13 is available.")
        self.assertEqual(result.citations[0].source_ids, [1])
        self.assertEqual(suggestions, "<div>Google Search suggestions</div>")
        self.assertEqual(diagnostics.finish_reason, "STOP")
        self.assertEqual(diagnostics.search_query_count, 1)
        self.assertEqual(diagnostics.support_count, 2)
        self.assertEqual(diagnostics.accepted_citation_count, 1)
        self.assertEqual(diagnostics.unplaced_support_count, 0)
        self.assertEqual(diagnostics.detail, "citations_accepted")
        self.assertEqual(markers, {len("Python 3.13 is available."): {1}})

    def test_extract_result_no_grounding_when_no_valid_citation(self) -> None:
        cases = [
            (
                "no_queries_or_supports_observed",
                _make_response(text="Answer without supports."),
            ),
            (
                "queries_without_supports",
                _make_response(
                    text="Answer with query only.",
                    web_search_queries=["something"],
                ),
            ),
            (
                "no_support_accepted",
                _make_response(
                    text="Answer.",
                    chunks=[
                        types.SimpleNamespace(
                            web=types.SimpleNamespace(title="Bad", uri="javascript:void(0)")
                        )
                    ],
                    supports=[
                        types.SimpleNamespace(
                            segment=_segment("Answer."),
                            grounding_chunk_indices=[0],
                        )
                    ],
                ),
            ),
            (
                "no_support_accepted",
                _make_response(
                    text="Actual answer.",
                    chunks=[
                        types.SimpleNamespace(
                            web=types.SimpleNamespace(title="Docs", uri="https://example.com")
                        )
                    ],
                    supports=[
                        types.SimpleNamespace(
                            segment=_segment("Different segment."),
                            grounding_chunk_indices=[0],
                        )
                    ],
                ),
            ),
        ]
        for expected_detail, resp in cases:
            with self.subTest(expected_detail=expected_detail, text=resp.text):
                result, suggestions, diagnostics, markers = MOD.extract_result(resp)
                self.assertEqual(result.status, "no_grounding")
                self.assertIsNone(result.answer)
                self.assertEqual(result.sources, [])
                self.assertEqual(result.citations, [])
                self.assertIsNone(suggestions)
                self.assertEqual(diagnostics.detail, expected_detail)
                self.assertEqual(markers, {})

    def test_extract_result_finish_reasons_and_empty_candidates(self) -> None:
        res_empty, _, diag_empty, _ = MOD.extract_result(_make_response(candidates=[]))
        self.assertEqual(res_empty.status, "no_answer")
        self.assertEqual(diag_empty.finish_reason, "none")

        res_prompt_blocked, _, _, _ = MOD.extract_result(
            _make_response(candidates=[], block_reason="SAFETY")
        )
        self.assertEqual(res_prompt_blocked.status, "blocked")

        res_max_tokens, _, diag_max, _ = MOD.extract_result(
            _make_response(finish_reason=MOD.types.FinishReason.MAX_TOKENS)
        )
        self.assertEqual(res_max_tokens.status, "incomplete")
        self.assertEqual(diag_max.finish_reason, "MAX_TOKENS")

        res_safety, _, diag_safety, _ = MOD.extract_result(
            _make_response(finish_reason=MOD.types.FinishReason.SAFETY)
        )
        self.assertEqual(res_safety.status, "blocked")
        self.assertEqual(diag_safety.finish_reason, "SAFETY")

        res_blank, _, _, _ = MOD.extract_result(_make_response(text="   "))
        self.assertEqual(res_blank.status, "no_answer")

    def test_utf8_citation_positions_with_japanese_and_emoji(self) -> None:
        part0 = types.SimpleNamespace(text="内部思考", thought=True)
        part1_text = "🚀 はじめに。"
        part2_text = "日本語と🎉絵文字の回答。"
        answer = part1_text + part2_text
        seg_text = "🎉絵文字の回答。"
        start_b = len("日本語と".encode("utf-8"))
        end_b = start_b + len(seg_text.encode("utf-8"))

        resp = _make_response(
            text=answer,
            finish_reason=MOD.types.FinishReason.STOP,
            parts=[
                part0,
                types.SimpleNamespace(text=part1_text, thought=False),
                types.SimpleNamespace(text=part2_text, thought=False),
            ],
            chunks=[
                types.SimpleNamespace(
                    web=types.SimpleNamespace(
                        title="JP Docs", uri="https://example.jp/docs"
                    )
                )
            ],
            supports=[
                types.SimpleNamespace(
                    segment=_segment(
                        seg_text, part_index=2, start_index=start_b, end_index=end_b
                    ),
                    grounding_chunk_indices=[0],
                )
            ],
            web_search_queries=["日本語 絵文字"],
        )

        result, _, diagnostics, markers = MOD.extract_result(resp)
        self.assertEqual(result.status, "ok")
        self.assertEqual(diagnostics.unplaced_support_count, 0)
        self.assertEqual(markers, {len(answer): {1}})
        rendered = MOD.model_text(result, markers)
        self.assertEqual(
            rendered,
            f"{answer} [1]\n\nSources:\n[1] JP Docs: https://example.jp/docs",
        )

    def test_unplaced_support_does_not_guess_repeated_phrase_or_bad_utf8(self) -> None:
        answer = "同じ語句と別の説明と同じ語句。"
        resp = _make_response(
            text=answer,
            finish_reason=MOD.types.FinishReason.STOP,
            chunks=[
                types.SimpleNamespace(
                    web=types.SimpleNamespace(
                        title="Example", uri="https://example.com/a"
                    )
                )
            ],
            supports=[
                types.SimpleNamespace(
                    segment=_segment("同じ語句"),
                    grounding_chunk_indices=[0],
                ),
                types.SimpleNamespace(
                    segment=_segment(
                        "同じ語句",
                        part_index=0,
                        start_index=1,  # Splits multi-byte UTF-8 sequence.
                        end_index=4,
                    ),
                    grounding_chunk_indices=[0],
                ),
            ],
        )

        result, _, diagnostics, markers = MOD.extract_result(resp)
        self.assertEqual(result.status, "ok")
        self.assertEqual(diagnostics.accepted_citation_count, 1)
        self.assertEqual(diagnostics.unplaced_support_count, 2)
        self.assertEqual(markers, {})
        rendered = MOD.model_text(result, markers)
        self.assertEqual(
            rendered,
            f"{answer}\n\nSources:\n[1] Example: https://example.com/a",
        )
        self.assertNotIn("[1]と", rendered)

    def test_model_text_for_non_ok_status(self) -> None:
        rendered = MOD.model_text(MOD.SearchResult(status="no_grounding"), {})
        self.assertEqual(
            rendered,
            "Search status: no_grounding. No grounded answer was returned.",
        )


class ServerBehaviorTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_tools_returns_web_search(self) -> None:
        server = MOD.build_server(object(), _make_config())
        self.assertEqual(server.name, "google-search")
        listed = await server.on_list_tools(None, None)
        self.assertEqual([t.name for t in listed.tools], ["web_search"])

    async def test_call_tool_ok_with_grounding_and_meta_only_suggestions(self) -> None:
        recorded: dict[str, object] = {}

        async def _generate_content(*, model, contents, config):
            recorded["model"] = model
            recorded["contents"] = contents
            recorded["config"] = config
            return _grounded_response()

        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=_generate_content)
        )
        server = MOD.build_server(client, _make_config(host_renders_suggestions=True))
        params = MOD.CallToolRequestParams(
            name="web_search", arguments={"query": "  latest python  "}
        )
        res = await server.on_call_tool(None, params)

        self.assertEqual(recorded["model"], "gemini-2.5-flash")
        self.assertEqual(recorded["contents"], "latest python")
        self.assertEqual(recorded["config"].max_output_tokens, MOD.MAX_OUTPUT_TOKENS)
        self.assertEqual(recorded["config"].candidate_count, 1)
        self.assertEqual(len(recorded["config"].tools), 1)
        self.assertFalse(hasattr(recorded["config"], "thinking_config"))
        self.assertEqual(res.structured_content["status"], "ok")
        self.assertEqual(res.structured_content["answer"], "Python 3.13 is available.")
        self.assertEqual(
            res.structured_content["sources"][0]["uri"], "https://docs.python.org/3/"
        )
        self.assertEqual(
            res.content[0].text,
            "Python 3.13 is available. [1]\n\nSources:\n[1] Python Docs: https://docs.python.org/3/",
        )
        self.assertEqual(
            res._meta,
            {"google-search/searchSuggestionsHtml": "<div>Google Search suggestions</div>"},
        )
        self.assertNotIn("searchSuggestionsHtml", res.content[0].text)

    async def test_call_tool_no_grounding_returns_no_grounding_status(self) -> None:
        async def _generate_content(**kwargs):
            return _make_response(
                text="Unverified claim without citations.",
                finish_reason=MOD.types.FinishReason.STOP,
                web_search_queries=["unverified topic"],
            )

        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=_generate_content)
        )
        server = MOD.build_server(client, _make_config(host_renders_suggestions=True))
        params = MOD.CallToolRequestParams(
            name="web_search", arguments={"query": "unverified topic"}
        )
        with self.assertLogs(MOD.LOG, level="INFO") as captured:
            res = await server.on_call_tool(None, params)

        self.assertEqual(res.structured_content["status"], "no_grounding")
        self.assertIsNone(res.structured_content["answer"])
        self.assertEqual(res.structured_content["sources"], [])
        self.assertEqual(
            res.content[0].text,
            "Search status: no_grounding. No grounded answer was returned.",
        )
        self.assertIsNone(res._meta)
        log_line = "\n".join(captured.output)
        self.assertIn("finish_reason=STOP", log_line)
        self.assertIn("search_query_count=1", log_line)
        self.assertIn("support_count=0", log_line)
        self.assertIn("accepted_citation_count=0", log_line)
        self.assertIn("unplaced_support_count=0", log_line)
        self.assertIn("grounding_detail=queries_without_supports", log_line)

    async def test_call_tool_without_host_rendering_skips_external_call(self) -> None:
        called = False

        async def _generate_content(**kwargs):
            nonlocal called
            called = True
            return _grounded_response()

        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=_generate_content)
        )
        server = MOD.build_server(client, _make_config(host_renders_suggestions=False))
        params = MOD.CallToolRequestParams(
            name="web_search", arguments={"query": "latest python"}
        )
        res = await server.on_call_tool(None, params)

        self.assertFalse(called)
        self.assertTrue(res.is_error)
        self.assertIn("HOST_RENDERING_NOT_CONFIGURED", res.content[0].text)

    async def test_call_tool_validation_and_unknown_tool(self) -> None:
        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=lambda **kw: None)
        )
        server = MOD.build_server(client, _make_config(host_renders_suggestions=True))

        unknown = await server.on_call_tool(
            None, MOD.CallToolRequestParams(name="other", arguments={"query": "x"})
        )
        self.assertTrue(unknown.is_error)
        self.assertIn("UNKNOWN_TOOL", unknown.content[0].text)

        bad_args_list = [
            {"query": "   "},
            {"query": "x" * (MOD.MAX_QUERY_CHARS + 1)},
            {"query": "ok", "extra": True},
            {"query": 123},
        ]
        for args in bad_args_list:
            with self.subTest(args=args):
                res = await server.on_call_tool(
                    None, MOD.CallToolRequestParams(name="web_search", arguments=args)
                )
                self.assertTrue(res.is_error)
                self.assertIn("INVALID_QUERY", res.content[0].text)

    async def test_call_tool_retry_policy_and_error_redaction(self) -> None:
        attempts = 0

        async def _flaky_generate(**kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise MOD.errors.APIError(429, "rate limit SUPER_SECRET_API_KEY")
            return _grounded_response()

        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=_flaky_generate)
        )
        server = MOD.build_server(client, _make_config(host_renders_suggestions=True))
        with mock.patch.object(MOD.asyncio, "sleep", mock.AsyncMock()):
            ok_res = await server.on_call_tool(
                None, MOD.CallToolRequestParams(name="web_search", arguments={"query": "q"})
            )
        self.assertEqual(attempts, 2)
        self.assertEqual(ok_res.structured_content["status"], "ok")

        auth_attempts = 0

        async def _auth_fail(**kwargs):
            nonlocal auth_attempts
            auth_attempts += 1
            raise MOD.errors.APIError(403, "forbidden key=SUPER_SECRET_API_KEY")

        auth_server = MOD.build_server(
            types.SimpleNamespace(models=types.SimpleNamespace(generate_content=_auth_fail)),
            _make_config(host_renders_suggestions=True),
        )
        err_res = await auth_server.on_call_tool(
            None, MOD.CallToolRequestParams(name="web_search", arguments={"query": "q"})
        )
        self.assertEqual(auth_attempts, 1)
        self.assertTrue(err_res.is_error)
        self.assertIn("AUTH_FAILED", err_res.content[0].text)
        self.assertNotIn("SUPER_SECRET_API_KEY", err_res.content[0].text)

    async def test_call_tool_rejects_when_concurrency_limit_reached(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()
        active = 0

        async def _slow_generate(**kwargs):
            nonlocal active
            active += 1
            if active == MOD.MAX_CONCURRENT_REQUESTS:
                started.set()
            await release.wait()
            return _grounded_response()

        server = MOD.build_server(
            types.SimpleNamespace(
                models=types.SimpleNamespace(generate_content=_slow_generate)
            ),
            _make_config(host_renders_suggestions=True),
        )
        params = MOD.CallToolRequestParams(name="web_search", arguments={"query": "q"})
        t1 = asyncio.create_task(server.on_call_tool(None, params))
        t2 = asyncio.create_task(server.on_call_tool(None, params))
        await started.wait()

        busy = await server.on_call_tool(None, params)
        self.assertTrue(busy.is_error)
        self.assertIn("BUSY", busy.content[0].text)

        release.set()
        r1, r2 = await asyncio.gather(t1, t2)
        self.assertEqual(r1.structured_content["status"], "ok")
        self.assertEqual(r2.structured_content["status"], "ok")

    async def test_generate_applies_thinking_budget_and_level(self) -> None:
        captured: list[object] = []

        async def _generate_content(*, model, contents, config):
            captured.append(config)
            return _grounded_response()

        client = types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=_generate_content)
        )
        await MOD.generate(client, _make_config(thinking_budget=0), "q1")
        await MOD.generate(client, _make_config(thinking_level="low"), "q2")

        self.assertEqual(captured[0].thinking_config.thinking_budget, 0)
        self.assertEqual(captured[1].thinking_config.thinking_level, "low")


if __name__ == "__main__":
    unittest.main()
