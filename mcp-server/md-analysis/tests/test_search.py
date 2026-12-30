"""Tests for search_docs ranking, exact requirement ID lookup, pagination, and cursor validation."""

from __future__ import annotations

import unittest

from markdown_analysis_mcp.config import AppConfig
from markdown_analysis_mcp.parser import parse_document
from markdown_analysis_mcp.search import search_sections


class SearchTests(unittest.TestCase):
    def setUp(self) -> None:
        cfg = AppConfig()
        self.docs = [
            parse_document(
                file_path="doc/spec/auth.md",
                raw_text=(
                    "# 認証要件\n"
                    "REQ-AUTH-003 ユーザー認証トークンの有効期限は30分以内とする。\n"
                    "## パスワード\n"
                    "8文字以上を必須とする。\n"
                ),
                mtime_ns=1,
                file_size=120,
                config=cfg,
            ),
            parse_document(
                file_path="doc/spec/billing.md",
                raw_text="# 課金仕様\n月額プランの請求処理を定義する。\n",
                mtime_ns=1,
                file_size=80,
                config=cfg,
            ),
        ]

    def test_exact_requirement_id_search(self) -> None:
        res = search_sections(self.docs, "REQ-AUTH-003", mode="exact")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["total_matches"], 1)
        self.assertEqual(res["results"][0]["file"], "doc/spec/auth.md")
        self.assertEqual(res["results"][0]["score"], 1.0)

    def test_hybrid_japanese_search(self) -> None:
        res = search_sections(self.docs, "ユーザー認証", mode="hybrid")
        self.assertEqual(res["status"], "ok")
        self.assertGreaterEqual(res["total_matches"], 1)
        self.assertEqual(res["results"][0]["heading"], "認証要件")

    def test_pagination_cursor_and_invalid_cursor(self) -> None:
        page1 = search_sections(self.docs, "doc/spec", mode="exact", max_results=1)
        self.assertGreater(page1["total_matches"], 1)
        self.assertTrue(page1["truncated"])
        self.assertIsNotNone(page1["next_cursor"])
        page2 = search_sections(
            self.docs, "doc/spec", mode="exact", max_results=1, cursor=str(page1["next_cursor"])
        )
        self.assertEqual(page2["status"], "ok")
        self.assertNotEqual(
            page1["results"][0]["section_id"], page2["results"][0]["section_id"]
        )
        bad = search_sections(self.docs, "認証", cursor="not-valid-base64!!!")
        self.assertEqual(bad["status"], "error")
        self.assertIn("cursor", str(bad["error"]).lower())

    def test_mk_devteam_lite_id_exact_and_hybrid_boost(self) -> None:
        cfg = AppConfig()
        docs = [
            parse_document(
                file_path="docs/design/auth.md",
                raw_text=(
                    "# Auth\n"
                    "## Overview\n"
                    "General authentication notes mentioning AC-01 in passing.\n"
                    "## Acceptance Criteria\n"
                    "- AC-01: Issue session cookie on valid TOTP.\n"
                ),
                mtime_ns=1,
                file_size=160,
                config=cfg,
            ),
            parse_document(
                file_path="docs/qa/auth.md",
                raw_text=(
                    "# Auth QA\n"
                    "| QA-01 | API | P0 | Valid TOTP | POST /api/auth/mfa | 200 OK (AC-01) |\n"
                ),
                mtime_ns=1,
                file_size=100,
                config=cfg,
            ),
        ]
        exact = search_sections(docs, "QA-01", mode="exact", output_mode="standard")
        self.assertEqual(exact["status"], "ok")
        self.assertEqual(exact["total_matches"], 1)
        self.assertEqual(exact["results"][0]["file"], "docs/qa/auth.md")
        self.assertEqual(exact["results"][0]["score"], 1.0)
        self.assertIn("QA-01", exact["results"][0]["requirement_ids"])
        self.assertIn("AC-01", exact["results"][0]["requirement_ids"])

        hybrid = search_sections(docs, "AC-01", mode="hybrid", output_mode="standard")
        self.assertEqual(hybrid["status"], "ok")
        self.assertGreaterEqual(hybrid["total_matches"], 2)
        for item in hybrid["results"]:
            self.assertIn("AC-01", item["requirement_ids"])

    def test_single_section_hybrid_multiword_search_matches(self) -> None:
        cfg = AppConfig()
        doc = parse_document(
            file_path="docs/design/overview.md",
            raw_text="# Overview\nUser authentication uses signed JWT tokens.\n",
            mtime_ns=1,
            file_size=60,
            config=cfg,
        )
        res = search_sections([doc], "JWT authentication", mode="hybrid")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["total_matches"], 1)
        self.assertGreater(float(res["results"][0]["score"]), 0.0)


if __name__ == "__main__":
    unittest.main()
