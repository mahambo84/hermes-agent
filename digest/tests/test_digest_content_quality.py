#!/usr/bin/env python3
"""Tests for digest_content_quality."""

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import (  # noqa: E402
    _africa_humanitarian_eligible,
    block_lead_sentence,
    build_intro_from_assessments,
    classify_primary_region_enhanced,
    event_military_political_eligible,
    explode_multi_topic_items,
    filter_events_for_block,
    finalize_blocks_payload,
    group_assessment_variants,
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

    def test_strip_dangling_preserves_paragraphs(self) -> None:
        from digest_content_quality import strip_dangling_leading_sentences  # noqa: E402

        raw = "В Вашингтоне перестрелка у Белого дома.\n\nВторой абзац без обрыва."
        out = strip_dangling_leading_sentences(raw)
        self.assertIn("\n\n", out)
        self.assertIn("Белого дома", out)
        self.assertIn("Второй абзац", out)

    def test_strip_template_event_lead(self) -> None:
        from digest_content_quality import strip_template_event_leads  # noqa: E402

        raw = (
            "Событие произошло 27 мая 2026 года и отражает эскалацию напряженности. "
            "Эфиопия готовится к выборам 1 июня 2026 года."
        )
        out = strip_template_event_leads(raw)
        self.assertNotRegex(out, r"(?i)событие произошло.*отражает")
        self.assertIn("Эфиопия", out)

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

    def test_ukraine_france_paragraphs_are_merged(self) -> None:
        raw = (
            "Франция вызвала российского посла в Париж после ударов.\n\n"
            "Франция выразила обеспокоенность угрозами украинским дипломатам."
        )
        out = polish_block_prose(raw, "ukraine_line", [{"thesis": raw, "significance_1_10": 8}])
        self.assertEqual(out.count("\n\n"), 0)
        self.assertIn("вызвала российского посла", out)
        self.assertIn("угрозами украинским дипломатам", out)

    def test_rf_conclusion_from_current_blocks_shape(self) -> None:
        from digest_content_quality import build_rf_conclusion_from_blocks  # noqa: E402

        blocks = [
            {
                "id": "ukraine_line",
                "digest_text": (
                    "США усилили поддержку Украины. "
                    "Министерство обороны Украины запускает операцию «Логистическая блокада». "
                    "Франция вызвала российского посла в Париж."
                ),
            },
            {
                "id": "middle_east",
                "digest_text": (
                    "США и Иран достигли соглашения о судоходстве через Ормуз. "
                    "Командир Хамаса Мухаммед Одех был убит израильским ударом в Газе."
                ),
            },
        ]
        out = build_rf_conclusion_from_blocks(blocks)
        self.assertIn("Логистическая блокада", out)
        self.assertRegex(out, r"(?i)ормуз|судоход")
        self.assertNotIn("эскалации и дипломатических сигналов", out.lower())

    def test_middle_east_vague_tension_paragraph_filtered(self) -> None:
        raw = (
            "США и Иран достигли предварительного соглашения о судоходстве.\n\n"
            "На Ближнем Востоке: напряженность сохраняется вокруг Израиля, Ливана и Йемена — "
            "США призывают стороны к деэскалации."
        )
        out = polish_block_prose(raw, "middle_east", [{"thesis": raw, "significance_1_10": 8}])
        self.assertIn("соглашения о судоходстве", out)
        self.assertNotIn("напряженность сохраняется вокруг Израиля, Ливана и Йемена", out)

    def test_evening_digest_quality_fixes_may28(self) -> None:
        from digest_content_quality import (  # noqa: E402
            build_rf_conclusion_from_blocks,
            normalize_publication_lexicon,
            polish_block_prose,
        )

        ukraine = (
            "Секретарь Совбеза России Сергей Шойгу допустил возможность появления ядерного оружия "
            "в Азиатско-Тихоокеанском регионе.\n\n"
            "Глава киевского режима В.Зеленский заявил о поставках Gripen.\n\n"
            "В ходе обсуждения она затронула вопрос уступок, которые Брюссель потребует от Москвы."
        )
        u_out = polish_block_prose(ukraine, "ukraine_line", [{"thesis": ukraine, "significance_1_10": 8}])
        self.assertNotIn("Азиатско-Тихоокеан", u_out)
        self.assertNotIn("она затронула", u_out)
        self.assertIn("Gripen", u_out)

        me = (
            "По данным израильских СМИ, целью удара стал глава иранского ополчения.\n\n"
            "Израиль нанес удар по ливанской столице Бейрут в рамках целевой операции."
        )
        me_out = polish_block_prose(me, "middle_east", [{"thesis": me, "significance_1_10": 8}])
        self.assertNotIn("целью удара стал глава иранского", me_out)
        self.assertIn("Бейрут", me_out)

        europe = (
            "Кая Каллас высказала позицию о недопущении российских войск в Грузии и Молдове.\n\n"
            "В Молдове рекордное число учащихся получат оценку «10» по умолчанию на бакалауреате.\n\n"
            "400 мэров соберутся на площади в Кишинёве."
        )
        e_out = polish_block_prose(europe, "europe", [{"thesis": europe, "significance_1_10": 8}])
        self.assertIn("Каллас", e_out)
        self.assertNotIn("бакалаурат", e_out.lower())

        africa = normalize_publication_lexicon(
            "Подтверждено 8 случаев, 246疑似 случаев и 80疑似 смертей."
        )
        self.assertNotIn("疑似", africa)
        self.assertIn("предполагаемых", africa)

        rf = build_rf_conclusion_from_blocks(
            [{"id": "middle_east", "digest_text": "Израиль нанес удар по Бейруту."}]
        )
        self.assertNotIn("Набатия", rf)

    def test_filter_keeps_all_sig7_plus_when_cap_exceeded(self) -> None:
        import os

        prev_cap = os.environ.get("DIGEST_BLOCK_MAX_EVENTS")
        prev_keep = os.environ.get("DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE")
        os.environ["DIGEST_BLOCK_MAX_EVENTS"] = "3"
        os.environ["DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE"] = "7"
        try:
            evs = [
                {
                    "news_id": f"ev_high_{i}",
                    "thesis": f"Военные действия в регионе {i}, обстрелы и потери.",
                    "significance_1_10": 8,
                }
                for i in range(5)
            ] + [
                {
                    "news_id": "ev_low",
                    "thesis": "Мягкая новость без военной лексики в Европе.",
                    "significance_1_10": 5,
                }
            ]
            kept = filter_events_for_block(evs, "africa", mode="daily")
            high_ids = {e["news_id"] for e in kept if e["news_id"].startswith("ev_high_")}
            self.assertEqual(len(high_ids), 5)
            self.assertNotIn("ev_low", {e["news_id"] for e in kept})
        finally:
            if prev_cap is None:
                os.environ.pop("DIGEST_BLOCK_MAX_EVENTS", None)
            else:
                os.environ["DIGEST_BLOCK_MAX_EVENTS"] = prev_cap
            if prev_keep is None:
                os.environ.pop("DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE", None)
            else:
                os.environ["DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE"] = prev_keep

    def test_group_assessment_variants_keeps_split_rows_separate(self) -> None:
        items = [
            {"news_id": "ev_x__v0", "thesis": "Первая часть события.", "significance_1_10": 8},
            {"news_id": "ev_x__v1", "thesis": "Вторая часть события.", "significance_1_10": 7},
        ]
        out = group_assessment_variants(items)
        self.assertEqual(len(out), 2)
        self.assertNotIn("variant_theses", out[0])

    def test_africa_humanitarian_low_sig(self) -> None:
        prev = os.environ.get("DIGEST_AFRICA_HUMANITARIAN_MIN_SIG")
        os.environ["DIGEST_AFRICA_HUMANITARIAN_MIN_SIG"] = "3"
        self.addCleanup(
            lambda: (
                os.environ.pop("DIGEST_AFRICA_HUMANITARIAN_MIN_SIG", None)
                if prev is None
                else os.environ.__setitem__("DIGEST_AFRICA_HUMANITARIAN_MIN_SIG", prev)
            )
        )
        self.assertTrue(
            _africa_humanitarian_eligible(
                "ВОЗ объявила вспышку Эболы в ДР Конго чрезвычайной ситуацией.",
                3,
            )
        )
        self.assertTrue(
            _africa_humanitarian_eligible(
                "Africa CDC продолжает мониторинг эпидемиологической ситуации в Африке.",
                3,
            )
        )
        self.assertTrue(
            _africa_humanitarian_eligible(
                "ВОЗ объявила вспышку Эболы в ДР Конго чрезвычайной ситуацией.",
                5,
            )
        )

    def test_ukraine_lead_prefers_diplomatic_over_casualty_ticker(self) -> None:
        block = {
            "id": "ukraine_line",
            "label": "Украина",
            "digest_text": (
                "Представитель США при Экономическом и Социальном Совете ООН Дэн Негреа заявил "
                "на заседании Совета Безопасности ООН, что решение России начать свое вторжение "
                "на Украину стало стратегической ошибкой. "
                "Также зафиксированы российские удары по Днепропетровской области (3 раненых), "
                "Херсонская область (3 убитых, 6 раненых)."
            ),
        }
        lead = block_lead_sentence(block)
        self.assertIn("Негреа", lead)
        self.assertNotRegex(lead, r"^Также")

    def test_archaeology_excluded_from_africa_block(self) -> None:
        item = {
            "thesis": (
                "Археологи обнаружили groundbreaking доказательство использования огня "
                "1,8 миллиона лет назад в PLOS One."
            ),
            "significance_1_10": 7,
        }
        self.assertFalse(event_military_political_eligible(item, "africa", mode="daily"))

    def test_finalize_rebuilds_bulleted_intro_from_blocks(self) -> None:
        edited_intro = (
            "Внешнеполитическая повестка за истекшие сутки сформирована событиями "
            "на Ближнем Востоке: Израиль и Иран обменялись ударами, Тегеран объявил ответные меры."
        )
        payload = {
            "header": {"generated_at_utc": "2026-06-09T06:59:19+00:00"},
            "generated_at_utc": "2026-06-09T06:59:19+00:00",
            "intro_overture": {
                "digest_text": edited_intro,
                "editorial_meta": {"mode": "single_stage"},
                "events_used": ["ev_1"],
            },
            "blocks": [
                {
                    "id": "ukraine_line",
                    "label": "Украина",
                    "digest_text": "Также зафиксированы удары по Харьковской области.",
                    "events_used": ["ev_2"],
                }
            ],
            "rf_conclusion": {"digest_text": "Для интересов РФ выпуск фиксирует риски."},
        }
        out = finalize_blocks_payload(payload)
        intro_text = str((out.get("intro_overture") or {}).get("digest_text") or "")
        self.assertIn("стали:", intro_text.lower())
        self.assertIn("— Украина:", intro_text)
        self.assertIn("Харьковской", intro_text)
        self.assertNotIn("Тегеран объявил", intro_text)


if __name__ == "__main__":
    unittest.main()
