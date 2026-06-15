#!/usr/bin/env python3
"""Tests for digest_blocks_editorial thresholds."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_blocks_editorial import _edit_region_block, _min_chars_for_llm  # noqa: E402


class DigestBlocksEditorialTests(unittest.TestCase):
    def test_russia_internal_lower_threshold(self) -> None:
        block = {"id": "russia_internal", "label": "Россия"}
        self.assertEqual(_min_chars_for_llm(block), 150)
        self.assertEqual(_min_chars_for_llm({"id": "ukraine_line"}), 400)

    def test_russia_block_196_chars_not_skipped_for_llm(self) -> None:
        text = (
            "Фронтовая сводка от 8 июня с.г.: на Херсонском направлении — противостояние через Днепр, "
            "российская артиллерия бьет по точкам запуска БпЛА в Антоновке, расчеты FPV поражают "
            "вражеские дзоты и доты."
        )
        self.assertGreaterEqual(len(text), 150)
        self.assertLess(len(text), 400)
        block = {
            "id": "russia_internal",
            "label": "Россия",
            "digest_text": text,
            "events_used": ["ev_test"],
        }
        with patch("digest_blocks_editorial._edit_block_single_stage", return_value=(text, {"mode": "single_stage"})):
            with patch("digest_blocks_editorial._two_stage_enabled_for_block", return_value=False):
                with patch("digest_blocks_editorial._deterministic_polish", side_effect=lambda t, *_a, **_k: t):
                    stage = _edit_region_block(
                        block,
                        editor_profile="digesteditor",
                        critic_profile="infovalidator",
                    )
        self.assertNotIn("skipped_llm", stage)


if __name__ == "__main__":
    unittest.main()
