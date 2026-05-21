#!/usr/bin/env python3
"""Tests for prefilter_translate script detection and gating."""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

_SCRIPTS = __import__("pathlib").Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import prefilter_translate as pt  # noqa: E402


class PrefilterTranslateTests(unittest.TestCase):
    def test_russian_skipped(self) -> None:
        self.assertFalse(pt.needs_prefilter_translation("Захарова обвинила Европарламент", "санкции против Китая"))

    def test_english_skipped(self) -> None:
        self.assertFalse(pt.needs_prefilter_translation("Trump says US could strike Iran", "military escalation"))

    def test_turkish_latin_skipped(self) -> None:
        self.assertFalse(pt.needs_prefilter_translation("Suriye bilmecesi çözüldü", "Ankara zirvesi"))

    def test_arabic_needs_translation(self) -> None:
        self.assertTrue(pt.needs_prefilter_translation("سوريا تشارك بمحادثات وزراء مالية", ""))

    def test_chinese_needs_translation(self) -> None:
        self.assertTrue(pt.needs_prefilter_translation("中国外长会见伊朗代表", "军事合作"))

    def test_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"HERMES_PREFILTER_TRANSLATE": "0"}, clear=False):
            self.assertFalse(pt.enabled())

    def test_apply_skips_when_disabled(self) -> None:
        item = {"candidate_id": "x1", "title": "سوريا", "body": ""}
        metrics: dict = {}
        with patch.dict(os.environ, {"HERMES_PREFILTER_TRANSLATE": "0"}, clear=False):
            out = pt.apply_prefilter_translations([item], filter_metrics=metrics)
        self.assertFalse(out["enabled"])
        self.assertNotIn("title_for_match", item)

    def test_hybrid_match_uses_translated(self) -> None:
        item = {
            "title": "سوريا",
            "title_for_match": "Сирия участвует в переговорах",
            "body": "",
            "body_for_match": "министры финансов G7",
        }
        t, b, _ = pt.hybrid_match_fields(item)
        self.assertIn("Сирия", t)
        self.assertIn("G7", b)


if __name__ == "__main__":
    unittest.main()
