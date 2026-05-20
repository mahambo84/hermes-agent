#!/usr/bin/env python3
"""Тесты x_content_quality (JS-wall, embedding text)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from x_content_quality import (  # noqa: E402
    build_x_embedding_text,
    extract_x_tweet_text_from_html,
    html_has_x_status_links,
    is_x_dom_garbage_text,
    is_x_page_blocked_html,
    is_x_page_blocked_text,
    keep_despite_vector_duplicate_flag,
    sanitize_x_post_text,
)


class TestXContentQuality(unittest.TestCase):
    def test_detects_js_wall(self) -> None:
        self.assertTrue(
            is_x_page_blocked_text(
                "JavaScript is not available. We've detected that JavaScript is disabled."
            )
        )

    def test_partial_render_with_status_links_not_wall(self) -> None:
        html = (
            "<noscript>JavaScript is not available.</noscript>"
            '<a href="/CENTCOM/status/2057114789797609582">tweet</a>'
        )
        self.assertTrue(html_has_x_status_links(html))
        self.assertFalse(is_x_page_blocked_html(html))

    def test_pure_js_wall_without_status_links(self) -> None:
        html = "<body>JavaScript is not available. Please enable JavaScript.</body>"
        self.assertFalse(html_has_x_status_links(html))
        self.assertTrue(is_x_page_blocked_html(html))

    def test_sanitize_js_wall_to_handle_status(self) -> None:
        raw = (
            '3);\"> @ZelenskyyUa · 3h <path d="M12.745. '
            "JavaScript is not available."
        )
        out = sanitize_x_post_text(raw, status_link="https://x.com/ZelenskyyUa/status/123")
        self.assertNotIn("JavaScript", out)
        self.assertIn("@ZelenskyyUa", out)
        self.assertIn("status:123", out)

    def test_keep_x_status_despite_vector_dup(self) -> None:
        self.assertTrue(
            keep_despite_vector_duplicate_flag(
                {"semantic_key": "xst_2057114789797609582", "source_url": "https://x.com/CENTCOM/status/2057114789797609582"}
            )
        )

    def test_embedding_dedupes_status_token(self) -> None:
        text, _ = build_x_embedding_text(
            title="@CENTCOM · 3h status:2057114789797609582",
            source_url="https://x.com/CENTCOM/status/2057114789797609582",
            source_feed="https://x.com/CENTCOM",
        )
        self.assertEqual(text.count("status:2057114789797609582"), 1)

    def test_extract_tweet_text_from_html(self) -> None:
        html = (
            '<article data-testid="tweet">'
            '<div data-testid="tweetText" lang="en">'
            "<span>US announces new sanctions on regional actors in the Middle East</span>"
            "</div></article>"
        )
        text = extract_x_tweet_text_from_html(html)
        self.assertIn("sanctions", text)
        self.assertGreater(len(text), 40)

    def test_embedding_uses_real_fulltext(self) -> None:
        body = (
            "US announces new sanctions on regional actors in the Middle East "
            "following diplomatic talks with European partners."
        )
        text, mode = build_x_embedding_text(
            title="@StateDept · 1h",
            full_text=body,
            source_url="https://x.com/StateDept/status/2056011858201764095",
            source_feed="https://x.com/StateDept",
        )
        self.assertEqual(mode, "full_text")
        self.assertIn("sanctions", text)
        self.assertNotIn("JavaScript", text)

    def test_embedding_ignores_blocked_fulltext(self) -> None:
        junk = "> @CENTCOM · 3h <path. JavaScript is not available."
        text, mode = build_x_embedding_text(
            title=junk,
            full_text=junk,
            source_url="https://x.com/CENTCOM/status/999",
            source_feed="https://x.com/CENTCOM",
        )
        self.assertEqual(mode, "title_feed")
        self.assertNotIn("JavaScript", text)
        self.assertTrue(is_x_dom_garbage_text(junk))


if __name__ == "__main__":
    unittest.main()
