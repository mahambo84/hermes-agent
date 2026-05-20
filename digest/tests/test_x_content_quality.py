#!/usr/bin/env python3
"""Тесты x_content_quality (JS-wall, embedding text)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from x_content_quality import (  # noqa: E402
    build_x_embedding_text,
    is_x_dom_garbage_text,
    is_x_page_blocked_text,
    sanitize_x_post_text,
)


class TestXContentQuality(unittest.TestCase):
    def test_detects_js_wall(self) -> None:
        self.assertTrue(
            is_x_page_blocked_text(
                "JavaScript is not available. We've detected that JavaScript is disabled."
            )
        )

    def test_sanitize_js_wall_to_handle_status(self) -> None:
        raw = (
            '3);\"> @ZelenskyyUa · 3h <path d="M12.745. '
            "JavaScript is not available."
        )
        out = sanitize_x_post_text(raw, status_link="https://x.com/ZelenskyyUa/status/123")
        self.assertNotIn("JavaScript", out)
        self.assertIn("@ZelenskyyUa", out)
        self.assertIn("status:123", out)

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
