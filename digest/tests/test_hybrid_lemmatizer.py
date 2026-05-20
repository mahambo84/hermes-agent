"""Tests for RU hybrid lemmatizer."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import sys

_SCRIPTS = __import__("pathlib").Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import hybrid_lemmatizer as hl  # noqa: E402


class HybridLemmatizerTests(unittest.TestCase):
    def test_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"HERMES_HYBRID_LEMMATIZE_RU": "0"}, clear=False):
            self.assertFalse(hl.lemmatize_enabled())

    def test_sanctions_lemma_match(self) -> None:
        with patch.dict(os.environ, {"HERMES_HYBRID_LEMMATIZE_RU": "1"}, clear=False):
            try:
                from pymorphy3 import MorphAnalyzer  # noqa: F401
            except ImportError:
                self.skipTest("pymorphy3 not installed")
            text = "введены новые санкциями против страны"
            hits = hl.count_lemma_hits(text, "санкции")
            self.assertGreaterEqual(hits, 1)

    def test_english_pass_through(self) -> None:
        with patch.dict(os.environ, {"HERMES_HYBRID_LEMMATIZE_RU": "1"}, clear=False):
            lemmas = hl.text_lemma_set("iran nuclear trump")
            self.assertIn("iran", lemmas)

    def test_fallback_substring_when_disabled(self) -> None:
        with patch.dict(os.environ, {"HERMES_HYBRID_LEMMATIZE_RU": "0"}, clear=False):
            counter = hl.make_hit_counter()
            self.assertEqual(counter("war in ukraine", "war"), 1)


if __name__ == "__main__":
    unittest.main()
