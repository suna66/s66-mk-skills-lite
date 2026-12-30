"""Unit tests for security-critical and pure helpers in web_search_mcp.py."""

import contextlib
import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


def _load_module() -> types.ModuleType:
    """Load web_search_mcp.py with lightweight stubs for third-party deps."""
    stubs: dict[str, types.ModuleType] = {}

    httpx = types.ModuleType("httpx")
    httpx.HTTPError = type("HTTPError", (Exception,), {})
    httpx.HTTPStatusError = type("HTTPStatusError", (httpx.HTTPError,), {})
    httpx.TimeoutException = type("TimeoutException", (httpx.HTTPError,), {})
    httpx.ConnectError = type("ConnectError", (httpx.HTTPError,), {})
    httpx.ConnectTimeout = type("ConnectTimeout", (httpx.TimeoutException,), {})
    httpx.Timeout = lambda v: v
    httpx.Response = object
    httpx.Client = object
    stubs["httpx"] = httpx

    trafilatura = types.ModuleType("trafilatura")
    trafilatura.extract = lambda body, **kwargs: body
    stubs["trafilatura"] = trafilatura

    cachetools = types.ModuleType("cachetools")

    class _TTLCache(dict):
        def __init__(self, maxsize: int = 0, ttl: int = 0, getsizeof: object = None) -> None:
            super().__init__()
            self.maxsize = maxsize
            self.ttl = ttl
            self.getsizeof = getsizeof

        def __setitem__(self, key, value) -> None:
            if callable(self.getsizeof) and self.getsizeof(value) > self.maxsize:
                raise ValueError("value too large")
            super().__setitem__(key, value)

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

    class _FakeBM25:
        def __init__(self, corpus):
            self.corpus = corpus

        def get_scores(self, terms):
            term_set = set(terms)
            return [sum(1.0 for tok in doc if tok in term_set) for doc in self.corpus]

    rbm.BM25Okapi = _FakeBM25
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


class _FakeResponse:
    def __init__(self, status_code: int = 200, headers: dict[str, str] | None = None, body: bytes = b"") -> None:
        self.status_code = status_code
        self.headers = headers or {"content-type": "text/plain; charset=utf-8"}
        self._body = body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            err = MOD.httpx.HTTPStatusError(f"HTTP {self.status_code}")
            err.response = self
            raise err

    def iter_bytes(self):
        if self._body:
            yield self._body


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

    def test_tokens_keeps_single_char_cjk_and_ranks_passages(self) -> None:
        self.assertIn("鍵", MOD._tokens("鍵"))
        self.assertIn("認証", MOD._tokens("認証方式"))
        text = "unrelated intro paragraph.\n\nAPI 鍵 ローテーション手順を記載します。"
        ranked = MOD._rank_passages(text, "鍵", 200)
        self.assertIn("API 鍵", ranked)
        text2 = "unrelated intro paragraph.\n\n秘密鍵のローテーション手順を記載します。"
        ranked2 = MOD._rank_passages(text2, "秘密鍵", 200)
        self.assertIn("秘密鍵", ranked2)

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
            # Auto without any proxy env var keeps trust_env=False so IP pinning remains active.
            self.assertEqual(MOD.get_proxy_config(), (None, False))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "auto", "ALL_PROXY": "http://all:8080"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), ("http://all:8080", False))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "auto", "HTTPS_PROXY": "http://env:8080"}, clear=True):
            self.assertEqual(MOD.get_proxy_config(), ("http://env:8080", False))

        with mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "invalid"}, clear=True):
            with self.assertRaisesRegex(ValueError, "Invalid WEB_SEARCH_PROXY_MODE"):
                MOD.get_proxy_config()

    def test_auto_mode_uses_ip_pinning_and_blocks_ssrf_redirect(self) -> None:
        recorded: list[tuple[str, dict[str, str], dict[str, object]]] = []

        class _Client:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            @contextlib.contextmanager
            def stream(self, method, url, headers=None, extensions=None):
                recorded.append((url, dict(headers or {}), dict(extensions or {})))
                if len(recorded) == 1:
                    yield _FakeResponse(status_code=200, body=b"hello pinned")
                else:
                    yield _FakeResponse(status_code=302, headers={"location": "http://127.0.0.1/secret"})

        fake_addr = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with (
            mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "auto"}, clear=True),
            mock.patch.object(MOD.httpx, "Client", _Client),
            mock.patch.object(MOD.socket, "getaddrinfo", return_value=fake_addr),
        ):
            body, is_html = MOD._fetch_content("https://example.com/page")
            self.assertEqual(body, "hello pinned")
            self.assertFalse(is_html)
            self.assertEqual(recorded[0][0], "https://93.184.216.34/page")
            self.assertEqual(recorded[0][1]["Host"], "example.com")
            self.assertEqual(recorded[0][2], {"sni_hostname": "example.com"})

            with self.assertRaisesRegex(ValueError, "blocked"):
                MOD._fetch_content("https://example.com/redirect")

    def test_proxy_mode_skips_local_dns_lookup(self) -> None:
        class _Client:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            @contextlib.contextmanager
            def stream(self, method, url, headers=None, extensions=None):
                yield _FakeResponse(status_code=200, body=b"via proxy")

        with (
            mock.patch.dict(
                os.environ,
                {"WEB_SEARCH_PROXY_MODE": "proxy", "WEB_SEARCH_PROXY": "http://corp:8080"},
                clear=True,
            ),
            mock.patch.object(MOD.httpx, "Client", _Client),
            mock.patch.object(MOD.socket, "getaddrinfo", side_effect=AssertionError("DNS should not be called")),
        ):
            body, _ = MOD._fetch_content("https://example.com/doc")
            self.assertEqual(body, "via proxy")

    def test_oversized_page_skips_cache_and_sanitizes_http_errors(self) -> None:
        huge = "A" * (MOD._PAGE_CACHE.maxsize + 10)
        with mock.patch.object(MOD, "_fetch_content", return_value=(huge, False)):
            out = MOD.fetch_page_content("https://example.com/big", max_chars=300, mode="beginning")
            self.assertTrue(out.startswith("AAA"))
            self.assertNotIn("https://example.com/big", MOD._PAGE_CACHE)

        secret_err = MOD.httpx.HTTPError("failed via http://user:secretpass@proxy.internal:8080")
        with mock.patch.object(MOD, "_fetch_content", side_effect=secret_err):
            msg = MOD.fetch_page_content("https://example.com/err")
            self.assertIn("Page fetch failed", msg)
            self.assertNotIn("secretpass", msg)
            self.assertNotIn("proxy.internal", msg)

    def test_cross_host_redirect_on_shared_ip_uses_fresh_client(self) -> None:
        client_instances = 0
        calls: list[tuple[int, str, str, str]] = []

        class _Client:
            def __init__(self, **kwargs):
                nonlocal client_instances
                client_instances += 1
                self.instance_id = client_instances
                self.kwargs = kwargs

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            @contextlib.contextmanager
            def stream(self, method, url, headers=None, extensions=None):
                host_hdr = (headers or {}).get("Host", "")
                sni = str((extensions or {}).get("sni_hostname", ""))
                calls.append((self.instance_id, url, host_hdr, sni))
                if len(calls) == 1:
                    yield _FakeResponse(
                        status_code=302,
                        headers={"location": "https://b.example/target", "content-length": "0"},
                    )
                else:
                    yield _FakeResponse(status_code=200, body=b"ok from b")

        shared_ip = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with (
            mock.patch.dict(os.environ, {"WEB_SEARCH_PROXY_MODE": "direct"}, clear=True),
            mock.patch.object(MOD.httpx, "Client", _Client),
            mock.patch.object(MOD.socket, "getaddrinfo", return_value=shared_ip),
        ):
            body, _ = MOD._fetch_content("https://a.example/start")
            self.assertEqual(body, "ok from b")
            self.assertEqual(len(calls), 2)
            # Must not reuse the TLS connection pool from a.example for b.example on the same IP.
            self.assertNotEqual(calls[0][0], calls[1][0])
            self.assertEqual(calls[0][3], "a.example")
            self.assertEqual(calls[1][3], "b.example")

    def test_blocks_obfuscated_ipv4_and_internal_hostnames(self) -> None:
        for bad_host in (
            "",
            "2130706433",
            "2852039166",
            "127.1",
            "127.0.1",
            "0x7f000001",
            "0x7f.0.0.1",
            "0177.0.0.1",
            "intranet",
            "jenkins",
            "metadata.google.internal",
            "service.localdomain",
            "router.home.arpa",
        ):
            self.assertTrue(MOD._is_disallowed_host(bad_host), f"Expected blocked: {bad_host}")
        self.assertFalse(MOD._is_disallowed_host("93.184.216.34"))
        self.assertFalse(MOD._is_disallowed_host("docs.python.org"))
        with self.assertRaises(ValueError):
            MOD._normalize_url("http://./path")

    def test_short_page_not_truncated_and_bm25_never_inverts_common_terms(self) -> None:
        short_page = "Intro about API.\n\nCode example without repeating query."
        with mock.patch.object(MOD, "_fetch_content", return_value=(short_page, False)):
            out = MOD.fetch_page_content(
                "https://example.com/short", query="API", max_chars=2000, mode="relevant"
            )
            self.assertEqual(out, short_page)

        # Even when a query term appears in 2 of 3 passages (which makes BM25Okapi IDF negative),
        # matching passages must still outrank the unrelated passage.
        text = "API key auth guide.\n\nAPI key auth rotation.\n\nCompletely unrelated footer."
        ranked = MOD._rank_passages(text, "API", 45)
        self.assertIn("API", ranked)
        self.assertNotIn("unrelated", ranked)


if __name__ == "__main__":
    unittest.main()
