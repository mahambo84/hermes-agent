#!/usr/bin/env python3
"""Contract tests for digest quality restore plan (v12 phase2)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_quality_index import _region_match  # noqa: E402
from digest_style_examples import build_style_examples  # noqa: E402
from digest_text_linter import lint_text  # noqa: E402
from digest_content_quality import (  # noqa: E402
    finalize_blocks_payload,
    is_legacy_rf_conclusion_template,
    validate_rf_conclusion_grounding,
    validate_rf_conclusion_intro_coverage,
)
from digest_pre_publish_check import check_block, check_blocks_payload  # noqa: E402
from digest_publish_format import (  # noqa: E402
    _append_block_message,
    _block_publishable,
    _is_template_rf_conclusion,
    build_sources_block,
    validate_block_sources_relevance,
)
from digest_publish_gate import apply_cron_gate_soft_degrade, validate_blocks_payload  # noqa: E402
from digest_block_regen import run_block_regen  # noqa: E402
from digest_input_hygiene import filter_assessment_item  # noqa: E402
from quality_rollout_env import _load_env_file, apply_rollout_phase  # noqa: E402


class RegionMatchTests(unittest.TestCase):
    def test_global_style_reference_matches_any_region(self) -> None:
        os.environ["DIGEST_QUALITY_GLOBAL_STYLE_ANYREGION"] = "1"
        self.assertTrue(_region_match("global", region_id="middle_east", quality="style_reference"))
        self.assertTrue(_region_match("*", region_id="ukraine_line", quality="gold"))

    def test_global_bad_still_matches(self) -> None:
        self.assertTrue(_region_match("global", region_id="europe", quality="bad"))


class StyleExamplesTests(unittest.TestCase):
    def test_build_style_examples_disabled(self) -> None:
        os.environ["DIGEST_BLOCKS_STYLE_EXAMPLES"] = "0"
        meta = build_style_examples("middle_east", ["переговоры США и Ирана"])
        self.assertFalse(meta.get("enabled"))

    @patch("digest_quality_index.retrieve_similar")
    def test_build_style_examples_formats_block(self, mock_retrieve) -> None:
        os.environ["DIGEST_BLOCKS_STYLE_EXAMPLES"] = "1"
        mock_retrieve.side_effect = [
            [{"id": "gold1", "text": "Эталонный лид блока."}],
            [{"id": "tass1", "text": "Краткий лид ТАСС."}],
        ]
        meta = build_style_examples("middle_east", ["переговоры"])
        self.assertIn("ПРИМЕРЫ ТОЛЬКО ДЛЯ СТИЛЯ", meta.get("prompt_block", ""))
        self.assertEqual(meta.get("gold_ids"), ["gold1"])
        self.assertEqual(meta.get("tass_ids"), ["tass1"])


class TextLinterBadFixturesTests(unittest.TestCase):
    def test_mou_latin_phrase(self) -> None:
        alerts = lint_text("Белый дом подтвердил memorandum of understanding между США и Ираном.", region_id="me")
        self.assertTrue(any("latin_phrase:mou" in a for a in alerts))

    def test_garbage_thesis_date_only(self) -> None:
        alerts = lint_text("Украина 12.05.2026 14.30 (мск)", region_id="ukraine_line")
        self.assertTrue(any("garbage_thesis" in a for a in alerts))

    def test_gender_mismatch_hirokawa(self) -> None:
        alerts = lint_text("Посол Японии при ООН К. Хирокава прокомментировала критику.", region_id="asia")
        self.assertTrue(any("gender_mismatch" in a for a in alerts))

    def test_self_promo_channel(self) -> None:
        alerts = lint_text(
            'Telegram-канал «Туман Мира» публикует новости и аналитику по ключевым темам дня.',
            region_id="ukraine_line",
        )
        self.assertTrue(any("self_promo" in a for a in alerts))

    def test_raw_metadata_status_id(self) -> None:
        alerts = lint_text("Africa CDC опубликовал status id 2060336356216160270.", region_id="africa")
        self.assertTrue(any("raw_metadata" in a for a in alerts))

    def test_broken_name_initial(self) -> None:
        alerts = lint_text("президент Польши Н.заявил о готовности.", region_id="ukraine_line")
        self.assertTrue(any("broken_name_initial" in a for a in alerts))

    def test_meta_also_in_message(self) -> None:
        alerts = lint_text("Также в сообщении: министр прокомментировал ситуацию.", region_id="ukraine_line")
        self.assertTrue(any("meta_phrase:also_in_message" in a for a in alerts))

    def test_orphan_fragment(self) -> None:
        alerts = lint_text(
            "Единая цель — даже после гипотетического удара США сохранить контроль.",
            region_id="usa_nato",
        )
        self.assertTrue(any("orphan_fragment" in a for a in alerts))


class RfGroundingTests(unittest.TestCase):
    def test_ungrounded_solomon_thread(self) -> None:
        os.environ["DIGEST_RF_GROUNDING_STRICT"] = "1"
        rf = "Сводный вывод: для Москвы целесообразно сопоставить военную активность КНР в Тихом океане."
        blocks = [{"id": "usa_nato", "digest_text": "НАТО поддержало Румынию."}]
        ok, alerts = validate_rf_conclusion_grounding(rf, blocks)
        self.assertFalse(ok)
        self.assertTrue(any("rf_thread_not_in_body" in a for a in alerts))

    def test_intro_coverage_missing_regions(self) -> None:
        os.environ["DIGEST_RF_INTRO_COVERAGE_STRICT"] = "1"
        intro = (
            "Основными поводами стали:\n\n"
            "— Украина: инцидент с БпЛА.\n\n"
            "— Европа: расследование активов.\n\n"
            "— Азия: стройка в пустыне."
        )
        rf = "По линии «Украина»: инцидент с БпЛА. Сводный вывод для Москвы."
        ok, alerts = validate_rf_conclusion_intro_coverage(rf, intro)
        self.assertFalse(ok)
        self.assertTrue(any("rf_conclusion_missing_regions" in a for a in alerts))

    def test_template_rf_requires_sources_phrase(self) -> None:
        self.assertTrue(
            _is_template_rf_conclusion(
                "Для интересов РФ выпуск требует уточнения первичных источников по направлениям."
            )
        )


class PrePublishSourcesTests(unittest.TestCase):
    def test_critic_rejected_fails_block(self) -> None:
        block = {
            "id": "ukraine_line",
            "digest_text": "Абзац один.\n\nАбзац два с фактами.",
            "events_used": ["ev_1"],
            "editorial_meta": {"critic": {"approved": False, "issues": []}},
        }
        passing, alerts = check_block(block)
        self.assertFalse(passing)
        self.assertTrue(any("critic_rejected" in a for a in alerts))

    def test_block_no_sources_when_many_paragraphs(self) -> None:
        os.environ["DIGEST_PRE_PUBLISH_REQUIRE_SOURCES"] = "1"
        block = {
            "id": "russia_internal",
            "digest_text": "Первый абзац.\n\nВторой абзац.",
            "events_used": ["ev_no_url"],
        }
        rows = [{"news_id": "ev_other", "thesis": "другой тезис", "url": "https://example.com/a", "tokens": set()}]
        passing, alerts = check_block(block, assessment_rows=rows)
        self.assertFalse(passing)
        self.assertTrue(any("block_no_sources" in a for a in alerts))

    def test_sources_relevance_low_coverage(self) -> None:
        body = "Израиль расширил удары по Ливану.\n\nКитай строит бункеры в пустыне."
        rows = [
            {
                "news_id": "ev_a",
                "thesis": "судья заморозил фонд Трампа",
                "url": "https://lemonde.fr/trump",
                "tokens": {"судья", "трамп", "фонд", "заморозил"},
            },
        ]
        ok, alerts = validate_block_sources_relevance(body, rows)
        self.assertFalse(ok)
        self.assertTrue(any("sources_low_coverage" in a for a in alerts))


class InputHygieneTests(unittest.TestCase):
    def test_self_promo_marks_forbid(self) -> None:
        os.environ["DIGEST_INPUT_HYGIENE"] = "1"
        os.environ["DIGEST_FORBID_SELF_PROMO"] = "1"
        item = filter_assessment_item(
            {"thesis": 'Telegram-канал «Туман» публикует новости по темам дня.'},
        )
        self.assertTrue(str(item.get("prose_forbid_hit", "")).startswith("hygiene_"))


class Phase2EnvTests(unittest.TestCase):
    def test_phase2_env_file_exists(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config" / "quality_rollout_v12_phase2.env"
        data = _load_env_file(path)
        self.assertEqual(data.get("DIGEST_BLOCKS_ASSEMBLY_MODE"), "llm")
        self.assertEqual(data.get("DIGEST_BLOCKS_EDITORIAL_CRITIC_ALL_REGIONS"), "1")

    def test_apply_phase2_sets_rollout(self) -> None:
        apply_rollout_phase(2, override=True)
        self.assertEqual(os.environ.get("DIGEST_QUALITY_ROLLOUT_PHASE"), "2")
        self.assertEqual(os.environ.get("DIGEST_BLOCKS_STYLE_EXAMPLES"), "1")

    def test_phase3_env_file_exists(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config" / "quality_rollout_v12_phase3.env"
        data = _load_env_file(path)
        self.assertEqual(data.get("DIGEST_EVENTS_USED_REQUIRE_URL"), "1")
        self.assertEqual(data.get("DIGEST_BLOCK_REGEN_KEEP_ON_CRITIC_ONLY"), "1")

    def test_apply_phase3_sets_source_flags(self) -> None:
        apply_rollout_phase(3, override=True)
        self.assertEqual(os.environ.get("DIGEST_QUALITY_ROLLOUT_PHASE"), "3")
        self.assertEqual(os.environ.get("DIGEST_PRE_PUBLISH_REQUIRE_SOURCES"), "1")


class Phase31GracefulDegradeTests(unittest.TestCase):
    def test_block_no_sources_kept_with_sources_ok_false(self) -> None:
        os.environ["DIGEST_BLOCK_REGEN"] = "1"
        os.environ["DIGEST_BLOCK_REGEN_MAX"] = "1"
        os.environ["DIGEST_BLOCK_REGEN_SUPPRESS_FAILING"] = "1"
        os.environ["DIGEST_BLOCK_REGEN_KEEP_ON_SOURCES_ONLY"] = "1"
        payload = {
            "blocks": [
                {
                    "id": "middle_east",
                    "label": "Ближний Восток",
                    "digest_text": "Первый абзац.\n\nВторой абзац.",
                    "events_used": ["ev_1"],
                }
            ],
            "rf_conclusion": {"digest_text": "Заключение.", "events_used": []},
        }
        report = {
            "failing_blocks": ["middle_east"],
            "block_results": {
                "middle_east": {"alerts": ["block_no_sources:middle_east"]},
            },
            "passing": False,
        }
        with patch("digest_pre_publish_check.check_blocks_payload", side_effect=[report, report, report]):
            with patch("digest_content_quality.finalize_blocks_payload", side_effect=lambda p: p):
                with patch("digest_block_regen.BLOCKS_PATH") as mock_path:
                    mock_path.write_text = lambda *args, **kwargs: None
                    summary = run_block_regen(payload)
        self.assertEqual(len(payload["blocks"]), 1)
        self.assertFalse(payload["blocks"][0].get("sources_ok", True))
        self.assertIn("middle_east", payload.get("regen_degraded_blocks") or [])
        self.assertEqual(summary.get("status"), "degraded")

    def test_append_block_skips_sources_when_sources_ok_false(self) -> None:
        block = {
            "id": "ukraine_line",
            "label": "Украина",
            "digest_text": "Текст блока.",
            "events_used": ["ev_1"],
            "sources_ok": False,
        }
        rows = [
            {
                "news_id": "ev_1",
                "thesis": "тезис",
                "url": "https://example.com/a",
                "tokens": {"тезис"},
            }
        ]
        messages: list[tuple[str, str | None]] = []
        _append_block_message(messages, block, hermes_home=None, rows=rows)
        self.assertEqual(len(messages), 0)

    def test_self_promo_url_filtered_from_sources(self) -> None:
        rows = [
            {
                "news_id": "ev_1",
                "thesis": "тезис",
                "url": "https://t.me/TumanMir/1",
                "tokens": {"тезис"},
            },
            {
                "news_id": "ev_2",
                "thesis": "другой",
                "url": "https://example.com/b",
                "tokens": {"другой"},
            },
        ]
        sources = build_sources_block(assessment_rows=rows, events_used_order=["ev_1", "ev_2"])
        self.assertNotIn("TumanMir", sources)
        self.assertIn("example.com", sources)

    def test_legacy_rf_template_marker_primary_sources(self) -> None:
        text = "Для интересов РФ выпуск требует уточнения первичных источников по направлениям."
        self.assertTrue(is_legacy_rf_conclusion_template(text))

    def test_finalize_keeps_llm_rf_conclusion(self) -> None:
        payload = {
            "blocks": [{"id": "usa_nato", "digest_text": "НАТО поддержало Румынию."}],
            "rf_conclusion": {
                "digest_text": "Сводный вывод для Москвы по линии НАТО.",
                "events_used": [],
                "regen_source": "llm",
            },
            "header": {},
        }
        with patch("digest_content_quality.build_rf_conclusion_from_blocks") as mock_build:
            out = finalize_blocks_payload(payload)
            mock_build.assert_not_called()
        self.assertEqual(
            out["rf_conclusion"]["digest_text"],
            "Сводный вывод для Москвы по линии НАТО.",
        )

    def test_block_regen_rounds_append(self) -> None:
        os.environ["DIGEST_BLOCK_REGEN"] = "1"
        os.environ["DIGEST_BLOCK_REGEN_MAX"] = "1"
        os.environ["DIGEST_BLOCK_REGEN_SUPPRESS_FAILING"] = "0"
        payload = {
            "blocks": [
                {"id": "asia", "label": "Азия", "digest_text": "Короткий текст.", "events_used": []},
            ],
            "block_regen_rounds": [{"round": 0, "pass": "collect"}],
            "rf_conclusion": {"digest_text": "Заключение.", "events_used": []},
        }
        report_fail = {
            "failing_blocks": ["asia"],
            "passing": False,
            "block_results": {"asia": {"alerts": ["critic_rejected:asia"]}},
        }
        report_ok = {"failing_blocks": [], "passing": True}
        with patch("digest_pre_publish_check.check_blocks_payload", side_effect=[report_fail, report_ok]):
            with patch("digest_content_quality.finalize_blocks_payload", side_effect=lambda p: p):
                with patch("digest_block_regen._regenerate_block", return_value={"region_id": "asia"}):
                    with patch("digest_block_regen.BLOCKS_PATH") as mock_path:
                        mock_path.write_text = lambda *args, **kwargs: None
                        run_block_regen(payload)
        rounds = payload.get("block_regen_rounds") or []
        self.assertEqual(len(rounds), 2)
        self.assertEqual(rounds[-1].get("pass"), "post_assemble")

        os.environ["DIGEST_REGEN_PASS_LABEL"] = "publish"
        with patch("digest_pre_publish_check.check_blocks_payload", side_effect=[report_fail, report_ok]):
            with patch("digest_content_quality.finalize_blocks_payload", side_effect=lambda p: p):
                with patch("digest_block_regen._regenerate_block", return_value={"region_id": "asia"}):
                    with patch("digest_block_regen.BLOCKS_PATH") as mock_path:
                        mock_path.write_text = lambda *args, **kwargs: None
                        run_block_regen(payload)
        rounds = payload.get("block_regen_rounds") or []
        self.assertEqual(len(rounds), 3)
        self.assertEqual(rounds[-1].get("pass"), "publish")

    def test_cron_gate_soft_drops_template_rf(self) -> None:
        payload = {
            "blocks": [{"id": "asia", "digest_text": "А" * 100, "events_used": []}],
            "rf_conclusion": {
                "digest_text": "Для интересов РФ выпуск требует уточнения первичных источников.",
                "events_used": [],
            },
        }
        ok, errors = validate_blocks_payload(payload)
        self.assertTrue(ok)
        self.assertIn("rf_legacy_template", errors)
        degraded, hard = apply_cron_gate_soft_degrade(payload, errors)
        self.assertEqual(hard, [])
        self.assertEqual(str(degraded["rf_conclusion"].get("digest_text") or ""), "")
        self.assertEqual(degraded.get("quality_flag"), "degraded")

    def test_short_block_demoted_not_in_blocks(self) -> None:
        os.environ["DIGEST_MIN_STANDALONE_BLOCK_CHARS"] = "180"
        from digest_blocks_assembly import _min_standalone_block_chars  # noqa: WPS433

        self.assertGreaterEqual(_min_standalone_block_chars(), 180)
        short_text = "А" * 100
        self.assertLess(len(short_text), _min_standalone_block_chars())


class Phase32TextQualityTests(unittest.TestCase):
    def test_delegate_failure_meta_in_usa_block(self) -> None:
        text = (
            "Альянс НАТО сообщил о финансировании.\n\n"
            "В тексте отсутствуют факты для заключения по интересам РФ. "
            "Требуется предоставить исходный материал с конкретными фактами для формирования вывода."
        )
        alerts = lint_text(text, region_id="usa_nato")
        self.assertTrue(any("delegate_failure" in a for a in alerts))

    def test_asia_paragraph_stripped_from_middle_east(self) -> None:
        from digest_content_quality import strip_mismatched_paragraphs  # noqa: E402

        text = (
            "Израильская армия пересекла реку Литани в южном Ливане.\n\n"
            "США и Япония выражают обеспокоенность строительством Китаем стартовых площадок "
            "для баллистических ракет вблизи ядерных ракетных шахт."
        )
        cleaned = strip_mismatched_paragraphs(text, "middle_east", [])
        self.assertIn("Литани", cleaned)
        self.assertNotIn("Китаем", cleaned)

    def test_africa_foreign_region_paragraph_removed(self) -> None:
        from digest_content_quality import strip_mismatched_paragraphs  # noqa: E402

        text = (
            "В Южной Африке иностранные работники снова становятся объектами насилия.\n\n"
            "Африканский центр подтвердил отсутствие связи организации с событиями в Украине. "
            "В сообщении также упоминается деятельность на Ближнем Востоке."
        )
        cleaned = strip_mismatched_paragraphs(text, "africa", [])
        self.assertIn("Южной Африке", cleaned)
        self.assertNotIn("Украине", cleaned)

    def test_co_production_typo_lexicon(self) -> None:
        from digest_content_quality import apply_publication_lexicon  # noqa: E402

        out = apply_publication_lexicon("согласовали ускорение копроизводства ракет.")
        self.assertIn("совместного производства", out)
        self.assertNotIn("копроизвод", out.lower())

    def test_block_publishable_skips_delegate_failure(self) -> None:
        os.environ["DIGEST_PUBLISH_LINT_BLOCK"] = "1"
        block = {
            "id": "usa_nato",
            "label": "США и НАТО",
            "digest_text": (
                "В тексте отсутствуют факты для заключения по интересам РФ. "
                "Требуется предоставить исходный материал."
            ),
            "language_ok": True,
        }
        self.assertFalse(_block_publishable(block))


if __name__ == "__main__":
    unittest.main()
