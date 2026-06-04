#!/usr/bin/env python3
"""Tests for digest_prose_sanitizer."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_prose_sanitizer import (  # noqa: E402
    detect_rt_ai_watermark,
    detect_site_chrome,
    detect_tg_digest_boilerplate,
    sanitize_prose,
    strip_rt_ai_watermark,
    strip_site_chrome,
    strip_telegram_digest_boilerplate,
    unescape_html_entities,
)


RT_CHROME_SAMPLE = (
    "Чернышов предложил маркировать продукты — РТ на русском Канал RT на Telegram.me "
    "Search Menu mobile Новости Мир Россия Чернышов предложил маркировать продукты"
)


class TestDigestProseSanitizer(unittest.TestCase):
    def test_detect_rt_chrome(self) -> None:
        self.assertTrue(detect_site_chrome(RT_CHROME_SAMPLE))

    def test_strip_rt_chrome(self) -> None:
        out = strip_site_chrome(RT_CHROME_SAMPLE, url_host="russian.rt.com")
        self.assertNotIn("Search Menu", out)
        self.assertNotIn("Канал RT на Telegram", out)
        self.assertIn("Чернышов", out)

    def test_tg_boilerplate(self) -> None:
        raw = "Ключевое за 31 мая с.г. ▪️Сводка ночных ударов по РФ и Украине."
        self.assertTrue(detect_tg_digest_boilerplate(raw))
        out = strip_telegram_digest_boilerplate(raw)
        self.assertNotIn("Ключевое за", out)

    def test_sanitize_prose_combined(self) -> None:
        out = sanitize_prose(RT_CHROME_SAMPLE, source_url="https://russian.rt.com/russia/news/1")
        self.assertFalse(detect_site_chrome(out))

    def test_rt_ai_watermark(self) -> None:
        raw = (
            "Сгенерировано с помощью ИИ &laquo;Пока Европа потихоньку отказывается "
            "от поддержки украинцев"
        )
        self.assertTrue(detect_rt_ai_watermark(raw))
        out = strip_rt_ai_watermark(unescape_html_entities(raw))
        self.assertNotIn("Сгенерировано с помощью ИИ", out)
        self.assertIn("Пока Европа", out)


if __name__ == "__main__":
    unittest.main()
