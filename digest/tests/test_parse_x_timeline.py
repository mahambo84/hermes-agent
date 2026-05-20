#!/usr/bin/env python3
"""Тесты парсера таймлайна X (относительные и абсолютные href)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_COLLECT = Path(__file__).resolve().parents[1] / "scripts" / "collect_sources.py"
_SPEC = importlib.util.spec_from_file_location("collect_sources", _COLLECT)
assert _SPEC and _SPEC.loader
cs = importlib.util.module_from_spec(_SPEC)
sys.modules["collect_sources"] = cs
_SPEC.loader.exec_module(cs)


class TestNormalizeXStatusHref(unittest.TestCase):
    def test_absolute_href(self) -> None:
        self.assertEqual(
            cs._normalize_x_status_href("https://x.com/StateDept/status/2056011858201764095"),
            "https://x.com/StateDept/status/2056011858201764095",
        )

    def test_relative_href(self) -> None:
        self.assertEqual(
            cs._normalize_x_status_href("/StateDept/status/2056011858201764095"),
            "https://x.com/StateDept/status/2056011858201764095",
        )

    def test_relative_analytics_stripped(self) -> None:
        self.assertEqual(
            cs._normalize_x_status_href("/StateDept/status/2056011858201764095/analytics"),
            "https://x.com/StateDept/status/2056011858201764095",
        )

    def test_invalid_href(self) -> None:
        self.assertIsNone(cs._normalize_x_status_href("/home"))


class TestSanitizeXPostText(unittest.TestCase):
    def test_strips_dom_garbage_and_adds_status(self) -> None:
        raw = ';"> @StateDept · 47m <path d="M12.745 20.54'
        out = cs.sanitize_x_post_text(raw, status_link="https://x.com/StateDept/status/2056011858201764095")
        self.assertIn("status:2056011858201764095", out)
        self.assertNotIn("<path", out)

    def test_js_wall_stripped_from_embedding_text(self) -> None:
        from x_content_quality import build_x_embedding_text, is_x_page_blocked_text

        junk = (
            '3);\"> @CENTCOM · 3h <path d="M12.745. '
            "JavaScript is not available. We've detected that Java"
        )
        self.assertTrue(is_x_page_blocked_text(junk))
        text, mode = build_x_embedding_text(
            title=junk,
            full_text=junk,
            source_url="https://x.com/CENTCOM/status/2057114789797609582",
            source_feed="https://x.com/CENTCOM",
        )
        self.assertNotIn("JavaScript is not available", text)
        self.assertNotIn("<path", text)
        self.assertIn("status:2057114789797609582", text)
        self.assertEqual(mode, "title_feed")


class TestParseXTimelineHtmlItems(unittest.TestCase):
    def test_tweet_text_block_in_timeline(self) -> None:
        html = (
            '<article data-testid="tweet">'
            '<a href="/StateDept/status/2056011858201764095"></a>'
            '<div data-testid="tweetText" lang="en">'
            "<span>US sanctions update on regional actors in Middle East</span>"
            "</div></article>"
        ).encode()
        items = cs.parse_x_timeline_html_items(
            html,
            "https://x.com/StateDept",
            source_id="x_bm_statedept",
            limit=6,
        )
        self.assertEqual(len(items), 1)
        self.assertIn("sanctions", items[0]["title"].lower())
        self.assertGreater(len(items[0]["body"]), 30)

    def test_relative_href_in_html(self) -> None:
        html = (
            '<a href="/StateDept/status/2056011858201764095">'
            "<span>US sanctions update on regional actors</span></a>"
        ).encode()
        items = cs.parse_x_timeline_html_items(
            html,
            "https://x.com/StateDept",
            source_id="x_bm_statedept",
            limit=6,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://x.com/StateDept/status/2056011858201764095")
        self.assertIn("sanctions", items[0]["title"].lower())

    def test_absolute_href_still_works(self) -> None:
        html = (
            '<a href="https://twitter.com/CENTCOM/status/1234567890123456789">'
            "<p>CENTCOM operational update</p></a>"
        ).encode()
        items = cs.parse_x_timeline_html_items(
            html,
            "https://x.com/CENTCOM",
            source_id="x_bm_centcom",
            limit=6,
        )
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["link"].startswith("https://x.com/CENTCOM/status/"))


if __name__ == "__main__":
    unittest.main()
