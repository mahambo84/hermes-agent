#!/usr/bin/env python3
"""Tests for telegram_storyline_merge."""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from telegram_storyline_merge import merge_telegram_storyline_bursts  # noqa: E402


class TelegramStorylineMergeTests(unittest.TestCase):
    def test_merges_burst_posts_same_channel(self) -> None:
        os.environ["HERMES_TELEGRAM_STORYLINE_MERGE"] = "1"
        base = datetime(2026, 5, 20, 10, 0, tzinfo=timezone.utc)
        rows = []
        for i, mid in enumerate((47763, 47764, 47765)):
            rows.append(
                {
                    "title": "Россия и Китай за диалог по Украине",
                    "body": f"Блок {i}: военное сотрудничество РФ и КНР.",
                    "link": f"https://t.me/novosti_ne_sakhar/{mid}",
                    "feed": "https://t.me/s/novosti_ne_sakhar",
                    "published_at": (base.replace(minute=i)).isoformat(),
                }
            )
        out, merged = merge_telegram_storyline_bursts(rows, window_minutes=240)
        self.assertEqual(merged, 1)
        self.assertEqual(len(out), 1)
        self.assertGreaterEqual(out[0].get("storyline_merge", {}).get("group_size", 0), 2)


if __name__ == "__main__":
    unittest.main()
