"""Unit tests for security-critical and pure helpers in web_search_mcp.py."""

import importlib.util
from pathlib import Path
import sys
import types
import unittest


def _load_module() -> types.ModuleType:
    """Load web_search_mcp.py with lightweight stubs for third-party deps."""
    stubs: dict[str, types.ModuleType] = {}

    httpx = types.ModuleType("httpx")
    httpx.HTTPError = type("HTTPError", (Exception,), {})
    stubs["httpx"] = httpx

    stubs["trafilatura"] = types.ModuleType("trafilatura")

    cachetools = types.ModuleType("cachetools")

    class _TTLCache(dict):
        def __init__(self, maxsize: int = 0, ttl: int = 0, getsizeof: object = None) -> None:
            super().__init__()
            self.maxsize = maxsize
            self.ttl = ttl
            self.getsizeof = getsizeof

    cachetools.TTLCache = _TTLCache
    stubs["cachetools"] = cachetools

    ddgs = types.ModuleType("ddgs")
    ddgs.DDGS = object
    stubs["ddgs"] = ddgs

    ddgs_exc = types.ModuleType("ddgs.exceptions")
    ddgs_exc.DDGSException = type("DDGSException", (Exception,), {})
    stubs["ddgs.exceptions"] = ddgs_exc

    mcp_mod = types.ModuleType("mcp")
    mcp_srv = types.ModuleType("mcp.server")
    mcp_fm = types.ModuleType("mcp.server.fastmcp")

    class _FastMCP:
        def __init__(self, name: str) -> None:
            self.name = name

        def tool(self):
            return lambda fn: fn

        def run(self) -> None:
            return None

    mcp_fm.FastMCP = _FastMCP
    stubs["mcp"] = mcp_mod
    stubs["mcp.server"] = mcp_srv
    stubs["mcp.server.fastmcp"] = mcp_fm

    rbm = types.ModuleType("rank_bm25")
    rbm.BM25Okapi = object
    stubs["rank_bm25"] = rbm

    previous = {name: sys.modules.get(name) for name in stubs}
    try:
        sys.modules.update(stubs)
        target = Path(__file__).resolve().parent / "web_search_mcp.py"
        spec = importlib.util.spec_from_file_location("web_search_mcp_under_test", target)
        if spec is None or spec.loader is None:
            raise RuntimeError("Failed to create module spec")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, old in previous.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


MOD = _load_module()


class WebSearchMcpTests(unittest.TestCase):
    def setUp(self) -> None:
        MOD._SEARCH_CACHE.clear()
        MOD._NEG_SEARCH_CACHE.clear()
        MOD._PAGE_CACHE.clear()

    def test_is_public_ip(self) -> None:
        self.assertTrue(MOD._is_public_ip("8.8.8.8"))
        self.assertFalse(MOD._is_public_ip("127.0.0.1"))
        self.assertFalse(MOD._is_public_ip("10.0.0.1"))
        self.assertFalse(MOD._is_public_ip("169.254.169.254"))
        self.assertFalse(MOD._is_public_ip("::ffff:127.0.0.1"))
        self.assertFalse(MOD._is_public_ip("::ffff:192.168.1.1"))
        self.assertFalse(MOD._is_public_ip("fe80::1%eth0"))

    def test_is_disallowed_host(self) -> None:
        self.assertTrue(MOD._is_disallowed_host("localhost"))
        self.assertTrue(MOD._is_disallowed_host("sub.localhost"))
        self.assertTrue(MOD._is_disallowed_host("printer.local"))
        self.assertTrue(MOD._is_disallowed_host("127.0.0.1"))
        self.assertFalse(MOD._is_disallowed_host("example.com"))

    def test_normalize_url(self) -> None:
        self.assertEqual(
            MOD._normalize_url("HTTPS://Example.COM:443/path?utm_source=x&a=1&fbclid=y#frag"),
            "https://example.com/path?a=1",
        )
        with self.assertRaisesRegex(ValueError, "Invalid port"):
            MOD._normalize_url("http://example.com:abc/")
        with self.assertRaisesRegex(ValueError, "Credentials"):
            MOD._normalize_url("https://user:pass@example.com/")

    def test_build_pinned_request(self) -> None:
        url, headers, ext = MOD._build_pinned_request(
            "https://example.com/path?a=1", "example.com", 443, "93.184.216.34"
        )
        self.assertEqual(url, "https://93.184.216.34/path?a=1")
        self.assertEqual(headers["Host"], "example.com")
        self.assertEqual(ext, {"sni_hostname": "example.com"})

        url6, headers6, ext6 = MOD._build_pinned_request(
            "https://example.com:8443/x", "example.com", 8443, "2001:db8::1"
        )
        self.assertEqual(url6, "https://[2001:db8::1]:8443/x")
        self.assertEqual(headers6["Host"], "example.com:8443")
        self.assertEqual(ext6, {"sni_hostname": "example.com"})

    def test_detect_charset(self) -> None:
        self.assertEqual(
            MOD._detect_charset(b'<meta charset="shift_jis">', None, is_html=True),
            "shift_jis",
        )
        self.assertEqual(
            MOD._detect_charset(b"hello", "no-such-encoding", is_html=False),
            "utf-8",
        )

    def test_input_validation_and_cache_copy(self) -> None:
        bad_search = MOD.search_web("test", max_results="abc")
        self.assertEqual(bad_search["status"], "error")
        self.assertEqual(bad_search["error"], "max_results must be an integer")
        self.assertEqual(bad_search["results"], [])
        self.assertEqual(
            MOD.fetch_page_content("https://example.com", max_chars="abc"),
            "Error: max_chars must be an integer",
        )
        MOD._SEARCH_CACHE[("copycheck", 5, "compact")] = [
            {"title": "a", "url": "https://example.com/", "snippet": "s"}
        ]
        response = MOD.search_web("copycheck", max_results=5, detail="compact")
        self.assertEqual(response["status"], "ok")
        response["results"][0]["title"] = "mutated"
        self.assertEqual(MOD._SEARCH_CACHE[("copycheck", 5, "compact")][0]["title"], "a")

    def test_classify_search_error(self) -> None:
        self.assertEqual(MOD._classify_search_error(RuntimeError("HTTP 429 rate limit"))[0], "rate_limit")
        self.assertEqual(MOD._classify_search_error(RuntimeError("DNS error: Query Refused"))[0], "dns_error")
        self.assertEqual(MOD._classify_search_error(TimeoutError("timed out"))[0], "timeout")
        self.assertEqual(MOD._classify_search_error(RuntimeError("No results found."))[0], "no_results")

    def test_get_proxy_config(self) -> None:
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "direct", "HTTPS_PROXY": "http://p:8080", "DDGS_PROXY": "http://d:8080"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), (None, False))
            client_kwargs, _ = MOD._ddgs_options()
            self.assertIsNone(client_kwargs["proxy"])
            self.assertTrue(client_kwargs["verify"])
            self.assertNotIn("DDGS_PROXY", os.environ)

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "proxy"}, clear=True):
            with self.assertRaisesRegex(ValueError, "WEB_SEARCH_PROXY is required"):
                MOD.get_proxy_config()

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "proxy", "WEB_SEARCH_PROXY": "http://corp:10080"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), ("http://corp:10080", False))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "auto"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), (None, True))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "auto", "HTTPS_PROXY": "http://env:8080"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), ("http://env:8080", False))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "invalid"}, clear=True):
            with self.assertRaisesRegex(ValueError, "Invalid WEB_SEARCH_PROXY_MODE"):
                MOD.get_proxy_config()


if __name__ == "__main__":
    unittest.main()
