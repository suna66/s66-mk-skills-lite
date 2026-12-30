"""Unit tests for google_search_mcp.py using standard-library stubs."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


def _load_module() -> types.ModuleType:
    """Load google_search_mcp.py with lightweight stubs for google-genai and mcp."""
    stubs: dict[str, types.ModuleType] = {}

    google_mod = types.ModuleType("google")
    genai_mod = types.ModuleType("google.genai")
    types_mod = types.ModuleType("google.genai.types")

    class _GoogleSearch:
        pass

    class _Tool:
        def __init__(self, google_search=None) -> None:
            self.google_search = google_search

    class _GenerateContentConfig:
        def __init__(self, tools=None) -> None:
            self.tools = tools or []

    class _HttpOptions:
        def __init__(self, timeout=None) -> None:
            self.timeout = timeout

    types_mod.GoogleSearch = _GoogleSearch
    types_mod.Tool = _Tool
    types_mod.GenerateContentConfig = _GenerateContentConfig
    types_mod.HttpOptions = _HttpOptions

    class _DummyClient:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.models = types.SimpleNamespace(generate_content=lambda **kw: None)

    genai_mod.Client = _DummyClient
    genai_mod.types = types_mod
    google_mod.genai = genai_mod

    mcp_mod = types.ModuleType("mcp")
    mcp_srv = types.ModuleType("mcp.server")

    class _MCPServer:
        def __init__(self, name: str) -> None:
            self.name = name

        def tool(self):
            return lambda fn: fn

        def run(self) -> None:
            return None

    mcp_srv.MCPServer = _MCPServer

    stubs["google"] = google_mod
    stubs["google.genai"] = genai_mod
    stubs["google.genai.types"] = types_mod
    stubs["mcp"] = mcp_mod
    stubs["mcp.server"] = mcp_srv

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


class GoogleSearchMcpTests(unittest.TestCase):
    def setUp(self) -> None:
        MOD._CACHED_CLIENT = None
        MOD._CACHED_CLIENT_KEY = None

    def test_server_instance_uses_mcp_v2_name(self) -> None:
        self.assertEqual(MOD.mcp.name, "google-search")

    def test_load_config_defaults_and_env_precedence(self) -> None:
        with mock.patch.dict(os.environ, {"VERTEX_API_KEY": "v-key"}, clear=True):
            cfg = MOD.load_config()
            self.assertEqual(cfg.api_key, "v-key")
            self.assertEqual(cfg.model, MOD.DEFAULT_MODEL)
            self.assertTrue(cfg.vertexai)
            self.assertEqual(cfg.timeout_ms, MOD.DEFAULT_TIMEOUT_MS)

        with mock.patch.dict(
            os.environ,
            {
                "GOOGLE_SEARCH_API_KEY": "dedicated-key",
                "VERTEX_API_KEY": "v-key",
                "GOOGLE_SEARCH_MODEL": "gemini-2.5-pro",
                "GOOGLE_SEARCH_VERTEXAI": "false",
                "GOOGLE_SEARCH_TIMEOUT_MS": "45000",
            },
            clear=True,
        ):
            cfg = MOD.load_config()
            self.assertEqual(cfg.api_key, "dedicated-key")
            self.assertEqual(cfg.model, "gemini-2.5-pro")
            self.assertFalse(cfg.vertexai)
            self.assertEqual(cfg.timeout_ms, 45000)

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "API key is not configured"):
                MOD.load_config()

        with mock.patch.dict(
            os.environ,
            {"VERTEX_API_KEY": "k", "GOOGLE_SEARCH_VERTEXAI": "maybe"},
            clear=True,
        ):
            with self.assertRaisesRegex(ValueError, "GOOGLE_SEARCH_VERTEXAI"):
                MOD.load_config()

    def test_web_search_calls_configured_model_and_appends_sources(self) -> None:
        recorded: dict[str, object] = {}

        class _FakeClient:
            def __init__(self, **kwargs) -> None:
                recorded["client_kwargs"] = kwargs
                self.models = self

            def generate_content(self, *, model, contents, config):
                recorded["model"] = model
                recorded["contents"] = contents
                recorded["config"] = config
                chunk1 = types.SimpleNamespace(
                    web=types.SimpleNamespace(title="Example Docs", uri="https://example.com/docs")
                )
                chunk2 = types.SimpleNamespace(
                    web=types.SimpleNamespace(title="Duplicate", uri="https://example.com/docs")
                )
                metadata = types.SimpleNamespace(grounding_chunks=[chunk1, chunk2])
                candidate = types.SimpleNamespace(grounding_metadata=metadata)
                return types.SimpleNamespace(text="Grounded answer.", candidates=[candidate])

        with (
            mock.patch.dict(
                os.environ,
                {"VERTEX_API_KEY": "secret-key", "GOOGLE_SEARCH_MODEL": "gemini-2.5-pro"},
                clear=True,
            ),
            mock.patch.object(MOD.genai, "Client", _FakeClient),
        ):
            out = MOD.web_search("latest Python version")
            self.assertIn("Grounded answer.", out)
            self.assertIn("Sources:", out)
            self.assertIn("[Example Docs](https://example.com/docs)", out)
            self.assertEqual(out.count("https://example.com/docs"), 1)
            self.assertEqual(recorded["model"], "gemini-2.5-pro")
            self.assertEqual(recorded["contents"], "latest Python version")
            self.assertEqual(recorded["client_kwargs"]["vertexai"], True)
            self.assertEqual(recorded["client_kwargs"]["api_key"], "secret-key")
            self.assertEqual(len(recorded["config"].tools), 1)

            no_src = MOD.web_search("latest Python version", include_sources=False)
            self.assertEqual(no_src, "Grounded answer.")

    def test_web_search_input_validation_fallback_and_error_redaction(self) -> None:
        self.assertIn("must not be empty", MOD.web_search("   "))
        self.assertIn("at most", MOD.web_search("x" * (MOD.MAX_QUERY_CHARS + 1)))
        self.assertIn("integer", MOD.web_search("test", max_chars=True))  # type: ignore[arg-type]
        self.assertIn("integer", MOD.web_search("test", max_chars="abc"))  # type: ignore[arg-type]

        class _EmptyClient:
            def __init__(self, **kwargs) -> None:
                self.models = self

            def generate_content(self, **kwargs):
                return types.SimpleNamespace(text="", candidates=[])

        with (
            mock.patch.dict(os.environ, {"VERTEX_API_KEY": "secret-key"}, clear=True),
            mock.patch.object(MOD.genai, "Client", _EmptyClient),
        ):
            self.assertEqual(MOD.web_search("query"), "検索結果を取得できませんでした。")

        class _FailingClient:
            def __init__(self, **kwargs) -> None:
                self.models = self

            def generate_content(self, **kwargs):
                err = RuntimeError("auth failed with key=SUPER_SECRET_API_KEY")
                err.code = 403  # type: ignore[attr-defined]
                raise err

        MOD._CACHED_CLIENT = None
        with (
            mock.patch.dict(os.environ, {"VERTEX_API_KEY": "SUPER_SECRET_API_KEY"}, clear=True),
            mock.patch.object(MOD.genai, "Client", _FailingClient),
        ):
            err_msg = MOD.web_search("query")
            self.assertIn("HTTP 403", err_msg)
            self.assertNotIn("SUPER_SECRET_API_KEY", err_msg)


if __name__ == "__main__":
    unittest.main()
