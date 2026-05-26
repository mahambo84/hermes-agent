#!/usr/bin/env python3
"""Tests for digest_content_quality."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import (  # noqa: E402
    block_lead_sentence,
    build_intro_from_assessments,
    classify_primary_region_enhanced,
    explode_multi_topic_items,
    filter_events_for_block,
    is_date_only_paragraph,
    is_multi_topic_thesis,
    normalize_publication_lexicon,
    polish_block_prose,
    strip_mismatched_paragraphs,
)


class DigestContentQualityTests(unittest.TestCase):
    def test_multi_topic_detected(self) -> None:
        thesis = (
            "Зеленский ожидает от США переговоров. "
            "Собянин сообщил о сбитии дронов у Москвы. "
            "Иран продолжает медиацию с Вашингтоном."
        )
        self.assertTrue(is_multi_topic_thesis(thesis))

    def test_explode_splits_items(self) -> None:
        items = [
            {
                "news_id": "ev_x",
                "thesis": (
                    "Зеленский ожидает от США переговоров. "
                    "Собянин сообщил о сбитии дронов у Москвы."
                ),
                "significance_1_10": 7,
            }
        ]
        out = explode_multi_topic_items(items)
        self.assertGreaterEqual(len(out), 2)
        self.assertTrue(any(str(r.get("news_id", "")).startswith("ev_x__p") for r in out))

    def test_sobyanin_not_europe_block(self) -> None:
        europe_pool = [
            {
                "news_id": "ev_uk",
                "thesis": "Великобритания выступила в Совбезе ООН по Украине.",
                "significance_1_10": 8,
            }
        ]
        text = (
            "Великобритания выступила в Совбезе.\n\n"
            "Собянин сообщил о сбитии трех беспилотников у Москвы."
        )
        polished = polish_block_prose(text, "europe", europe_pool)
        self.assertIn("Великобритания", polished)
        self.assertNotIn("Собянин", polished)

    def test_mali_stripped_from_ukraine_without_pool(self) -> None:
        text = "Линия фронта обострилась.\n\nПовстанцы в Мали сбили дрон Shahed."
        pool = [{"thesis": "Линия фронта обострилась.", "significance_1_10": 8}]
        out = strip_mismatched_paragraphs(text, "ukraine", pool)
        self.assertNotIn("Мали", out)

    def test_normalize_outright(self) -> None:
        self.assertIn("окончательно", normalize_publication_lexicon("end war outright"))

    def test_filter_soft_moldova(self) -> None:
        evs = [
            {
                "news_id": "ev_m",
                "thesis": "Министр Молдовы посетила агрофорум в Италии.",
                "significance_1_10": 3,
            },
            {
                "news_id": "ev_w",
                "thesis": "Частные железнодорожные компании в Германии предупредили о риске банкротств.",
                "significance_1_10": 8,
            },
        ]
        kept = filter_events_for_block(evs, "europe", mode="daily")
        ids = {e["news_id"] for e in kept}
        self.assertIn("ev_w", ids)
        self.assertNotIn("ev_m", ids)

    def test_classify_un_sc_boosts_ukraine(self) -> None:
        item = {
            "thesis": "На заседании Совбеза ООН Небензя показал материалы по Старобельску.",
            "title": "",
        }
        self.assertEqual(classify_primary_region_enhanced(item), "ukraine_line")

    def test_intro_not_copying_block_opening(self) -> None:
        approved = [
            {"news_id": "a", "thesis": "Удар по инфраструктуре в Харькове усилил давление.", "significance_1_10": 9},
            {"news_id": "b", "thesis": "Израиль сохраняет блокаду сектора Газа.", "significance_1_10": 8},
        ]
        blocks = [
            {
                "label": "Украина",
                "digest_text": "На линии фронта зафиксированы новые обстрелы.\n\nДополнительный абзац.",
                "events_used": ["a"],
            }
        ]
        intro, _ = build_intro_from_assessments(approved, blocks)
        self.assertIn("Харькове", intro)
        self.assertNotIn("На линии фронта", intro)
        self.assertGreater(len(intro), 30)

    def test_usa_thesis_goes_other(self) -> None:
        item = {"thesis": "США ужесточили правила USCIS для грин-карт.", "title": ""}
        self.assertEqual(classify_primary_region_enhanced(item), "usa_nato")

    def test_date_only_paragraph_rejected_for_lead(self) -> None:
        self.assertTrue(is_date_only_paragraph("Вторник, 26 мая 2026 года, 6:42 (мск)"))
        block = {
            "id": "europe",
            "label": "Европа",
            "digest_text": (
                "Вторник, 26 мая 2026 года, 6:42 (мск)\n\n"
                "На европейском континенте образовался тепловой купол, "
                "вызвавший экстремальную жару в Великобритании, Франции и Испании."
            ),
        }
        lead = block_lead_sentence(block)
        self.assertIn("тепловой купол", lead)
        self.assertNotIn("Вторник", lead)


if __name__ == "__main__":
    unittest.main()
