#!/usr/bin/env python3
"""Тесты проверки русского языка в блоках сводки."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_language_guard import (  # noqa: E402
    cyrillic_letter_ratio,
    is_russian_digest_text,
    is_russian_thesis,
    language_quality_report,
)


class DigestLanguageGuardTests(unittest.TestCase):
    def test_russian_ok(self) -> None:
        text = (
            "В Европе обсуждают новый пакет мер поддержки оборонной промышленности. "
            "Параллельно в Брюсселе проходят консультации по срокам поставок."
        )
        self.assertTrue(is_russian_digest_text(text))

    def test_english_rejected(self) -> None:
        text = (
            "The President said that military forces would be deployed according to "
            "government officials and reported conflict in the region. Countries announced "
            "new measures for the alliance and security cooperation."
        )
        self.assertFalse(is_russian_digest_text(text))

    def test_mixed_en_ru_fragment_rejected(self) -> None:
        text = (
            "Основная динамика периода формируется вокруг событий: Russian President Vladimir Putin "
            "and Belarusian President Alexander Lukashenko launched joint military exercises "
            "involving nuclear forces of both countries."
        )
        self.assertFalse(is_russian_digest_text(text))
        rep = language_quality_report(text)
        self.assertFalse(rep["language_ok"])
        self.assertTrue(
            "untranslated_english_fragment" in rep["language_alerts"]
            or "english_paragraph_detected" in rep["language_alerts"]
            or "high_latin_word_ratio" in str(rep["language_alerts"])
        )

    def test_mixed_ratio(self) -> None:
        text = "NATO and EU leaders met in Brussels for talks."
        self.assertLess(cyrillic_letter_ratio(text), 0.55)
        self.assertFalse(is_russian_digest_text(text))

    def test_russian_thesis(self) -> None:
        self.assertTrue(
            is_russian_thesis("В Харьковской области зафиксированы обстрелы инфраструктуры.")
        )
        self.assertFalse(
            is_russian_thesis("Russian forces announced new deployment near the border.")
        )


if __name__ == "__main__":
    unittest.main()
