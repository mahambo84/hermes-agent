#!/usr/bin/env python3
"""Tests for digest_content_quality."""

from __future__ import annotations

import re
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
    is_dangling_sentence_fragment,
    is_date_only_paragraph,
    is_multi_topic_thesis,
    normalize_publication_lexicon,
    paragraph_publishable,
    polish_block_prose,
    split_sentences,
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

    def test_split_sentences_preserves_currency_abbrev(self) -> None:
        text = (
            "Космические силы США заключили с SpaceX контракт на 2,29 млрд долл. "
            "на создание военной сети космических данных."
        )
        parts = split_sentences(text)
        self.assertEqual(len(parts), 1)
        self.assertIn("SpaceX", parts[0])
        self.assertNotRegex(parts[0], r"^На создание")

    def test_dangling_fragment_not_publishable(self) -> None:
        frag = "На создание военной сети космических данных."
        self.assertTrue(is_dangling_sentence_fragment(frag))
        self.assertFalse(paragraph_publishable(frag))

    def test_other_world_lead_skips_dangling_tail(self) -> None:
        block = {
            "id": "other_world",
            "label": "Другие регионы мира",
            "digest_text": (
                "На создание военной сети космических данных. "
                "На заседании экспертного совета в Российском военно-историческом обществе "
                "вспыхнула дискуссия вокруг трактовки периода нахождения Киргизии в составе "
                "Российской империи и СССР."
            ),
        }
        lead = block_lead_sentence(block)
        self.assertIn("экспертного совета", lead)
        self.assertNotRegex(lead, r"^На создание")

    def test_polish_intro_lead_strips_pritom(self) -> None:
        from digest_content_quality import polish_intro_bullet_line, polish_intro_lead  # noqa: E402

        self.assertIn(
            "Франция",
            polish_intro_lead(
                "При этом франция вызвала российского посла в Париж после массированных ударов."
            ),
        )
        self.assertIn(
            "США",
            polish_intro_lead("При этом сША и Иран достигли предварительного соглашения о судоходстве."),
        )
        bullet = polish_intro_bullet_line(
            "— Ближний Восток: При этом сША и Иран достигли предварительного соглашения."
        )
        self.assertIn("США", bullet)
        self.assertNotRegex(bullet, r":\s*При этом")

    def test_ensure_paragraph_structure_splits_wall(self) -> None:
        from digest_content_quality import ensure_block_paragraph_structure  # noqa: E402

        wall = " ".join([f"Предложение номер {i} с фактом." for i in range(1, 10)])
        out = ensure_block_paragraph_structure(wall, max_sentences_per_paragraph=3)
        self.assertGreaterEqual(out.count("\n\n"), 2)

    def test_trim_discourse_limits_connectors(self) -> None:
        from digest_content_quality import trim_block_discourse_connectors  # noqa: E402

        raw = (
            "Франция вызвала посла. При этом ВСУ атаковали Крым. "
            "В то же время ПВО отработала. На этом фоне враг отступил. "
            "Одновременно зафиксированы удары."
        )
        out = trim_block_discourse_connectors(raw)
        self.assertLessEqual(
            len(re.findall(r"(?i)при этом|в то же время|на этом фоне|одновременно", out)),
            1,
        )

    def test_weave_one_thesis_per_paragraph(self) -> None:
        from digest_content_quality import weave_theses_to_block_text  # noqa: E402

        theses = [
            "США усилили поддержку Украины, включая поставки оружия.",
            "Франция вызвала российского посла в Париж после ударов по Украине.",
            "ВС РФ нанесли удары по объектам в Днепропетровской области.",
        ]
        out = weave_theses_to_block_text(theses, "ukraine_line", max_paragraphs=4)
        self.assertGreaterEqual(out.count("\n\n"), 2)
        self.assertNotIn("При этом франция", out.lower())


if __name__ == "__main__":
    unittest.main()
