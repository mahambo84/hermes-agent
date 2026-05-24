#!/usr/bin/env python3
"""Тесты форматирования по-блочной публикации v2."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_publish_format import format_region_blocks_delivery  # noqa: E402


class DigestBlocksPublishFormatTests(unittest.TestCase):
    def test_v2_sequence_with_intro_and_tails(self) -> None:
        payload = {
            "status": "ok",
            "header": {
                "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
                "header_line": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА 21 мая 2026 г. 06.00 (мск)",
                "date_msk": "21 мая 2026 г. 06.00 (мск)",
            },
            "intro_overture": {
                "digest_text": "Главная динамика дня — давление на линию фронта и дипломатические контакты.",
                "events_used": ["ev_i1"],
                "language_ok": True,
            },
            "blocks": [
                {
                    "id": "europe",
                    "label": "Европа",
                    "digest_text": "Текст по Европе.",
                    "events_used": ["ev_e1"],
                    "language_ok": True,
                },
                {
                    "id": "ukraine",
                    "label": "Украина",
                    "digest_text": "Текст по Украине.",
                    "events_used": ["ev_u1"],
                    "language_ok": True,
                },
            ],
            "tails_block": {
                "id": "tails",
                "label": "Прочее и выпавшие хвосты",
                "digest_text": "Событие в Африке.",
                "events_used": ["ev_t1"],
                "language_ok": True,
            },
            "rf_conclusion": {
                "digest_text": "Нити выпуска для интересов РФ.",
                "events_used": ["ev_u1"],
                "language_ok": True,
            },
        }
        messages = format_region_blocks_delivery(payload)
        bodies = [m[0] for m in messages if (m[0] or "").strip()]
        self.assertGreaterEqual(len(messages), 5)
        opener = messages[0][0]
        self.assertIn("ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", opener)
        self.assertIn("мая", opener)
        self.assertIn("Главная динамика", opener)
        joined = "\n".join(bodies)
        self.assertIn("Европа:", joined)
        self.assertIn("Украина:", joined)
        self.assertIn("Прочее и выпавшие хвосты:", joined)
        self.assertIn("ЗАКЛЮЧЕНИЕ:", joined)
        self.assertNotIn("[1]", joined)
        self.assertIsNone(messages[-1][1], "заключение без повторных ИСТОЧНИКИ")

    def test_template_conclusion_not_published(self) -> None:
        payload = {
            "status": "ok",
            "header": {"title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", "date_msk": "22.05 (мск)"},
            "blocks": [
                {
                    "id": "ukraine",
                    "label": "Украина",
                    "digest_text": "Текст по Украине " * 20,
                    "events_used": ["ev_u1"],
                    "language_ok": True,
                },
            ],
            "rf_conclusion": {
                "digest_text": (
                    "Для интересов Российской Федерации в данном выпуске выделяются следующие нити.\n\n"
                    "По направлению «Украина» сохраняется повышенная турбулентность; "
                    "требуется мониторинг первичных источников и оценка последствий для внешней политики и безопасности РФ."
                ),
                "events_used": [],
                "language_ok": True,
            },
        }
        messages = format_region_blocks_delivery(payload)
        bodies = [m[0] for m in messages]
        self.assertFalse(any("ЗАКЛЮЧЕНИЕ" in b for b in bodies))

    def test_skips_non_russian_block(self) -> None:
        payload = {
            "status": "ok",
            "header": {
                "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
                "header_line": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА 21 мая 2026 г. 06.00 (мск)",
                "date_msk": "21 мая 2026 г. 06.00 (мск)",
            },
            "blocks": [
                {
                    "id": "europe",
                    "label": "Европа",
                    "digest_text": "The President said military forces deployed.",
                    "events_used": ["ev_e1"],
                    "language_ok": False,
                },
                {
                    "id": "ukraine",
                    "label": "Украина",
                    "digest_text": "На линии фронта зафиксированы обстрелы.",
                    "events_used": ["ev_u1"],
                    "language_ok": True,
                },
            ],
            "rf_conclusion": {
                "digest_text": "Заключение на русском.",
                "events_used": [],
                "language_ok": True,
            },
        }
        messages = format_region_blocks_delivery(payload)
        bodies = [m[0] for m in messages]
        self.assertFalse(any("Европа:" in b for b in bodies))
        self.assertTrue(any("Украина:" in b for b in bodies))


if __name__ == "__main__":
    unittest.main()
