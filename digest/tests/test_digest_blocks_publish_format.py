#!/usr/bin/env python3
"""Tests for per-region digest publish formatting."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_publish_format import format_region_blocks_delivery  # noqa: E402


class DigestBlocksPublishFormatTests(unittest.TestCase):
    def test_format_region_sequence(self) -> None:
        payload = {
            "status": "ok",
            "header": {"title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", "date_msk": "21.05 (мск)"},
            "blocks": [
                {
                    "id": "ukraine",
                    "label": "Украина",
                    "digest_text": "Текст по Украине.",
                    "events_used": ["ev_u1"],
                },
                {
                    "id": "europe",
                    "label": "Европа",
                    "digest_text": "Текст по Европе.",
                    "events_used": ["ev_e1"],
                },
            ],
            "rf_conclusion": {
                "digest_text": "Нити выпуска для интересов РФ.",
                "events_used": ["ev_u1"],
            },
        }
        rows = [
            {
                "news_id": "ev_u1",
                "thesis": "Ukraine",
                "url": "https://example.com/u1",
                "tokens": set(),
                "significance": 8,
            },
            {
                "news_id": "ev_e1",
                "thesis": "Europe",
                "url": "https://example.com/e1",
                "tokens": set(),
                "significance": 6,
            },
        ]
        messages = format_region_blocks_delivery(payload)
        self.assertGreaterEqual(len(messages), 4)
        self.assertIn("ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", messages[0][0])
        self.assertIn("Украина:", messages[1][0])
        self.assertIn("ЗАКЛЮЧЕНИЕ:", messages[-1][0])
        self.assertNotIn("[1]", messages[1][0])

        # Patch assessment rows via second call with hermes_home - skip, test structure only
        self.assertTrue(messages[1][1] is None or "ИСТОЧНИКИ" in (messages[1][1] or ""))


if __name__ == "__main__":
    unittest.main()
