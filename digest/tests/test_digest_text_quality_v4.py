#!/usr/bin/env python3
"""Regression tests for digest text quality v4 (23.05.2026 evening issues)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import (  # noqa: E402
    count_verification_prefixes,
    dedupe_block_heading,
    event_military_political_eligible,
    format_digest_publication_header,
    intro_opener_valid,
    paragraph_allowed_in_block,
    polish_block_prose,
    polish_intro_overture,
    strip_leading_discourse_connectors,
    strip_rf_conclusion_from_text,
    strip_verification_boilerplate,
    structure_block_prose,
)
from digest_rf_conclusion_guard import has_semantic_inversion, validate_rf_conclusion  # noqa: E402
from digest_source_policy import annotate_verification_meta, mark_in_body_enabled  # noqa: E402


class DigestTextQualityV4Tests(unittest.TestCase):
    def test_mark_in_body_disabled(self) -> None:
        self.assertFalse(mark_in_body_enabled())

    def test_annotate_does_not_prefix_thesis(self) -> None:
        item = {
            "news_id": "x",
            "thesis": "ВСУ заявили об ударе по объекту в Новороссийске.",
            "requires_verification": True,
            "confidence": 0.2,
        }
        out = annotate_verification_meta([item])[0]
        self.assertNotIn("требует верификации", out["thesis"].lower())
        self.assertTrue(out.get("needs_verification_mark"))

    def test_strip_verification_prefix(self) -> None:
        raw = (
            "По данным мониторинга; требует верификации. "
            "Генштаб ВСУ заявил об ударах по объектам."
        )
        cleaned = strip_verification_boilerplate(raw)
        self.assertNotIn("мониторинга", cleaned.lower())
        self.assertIn("Генштаб", cleaned)
        self.assertEqual(count_verification_prefixes(cleaned), 0)

    def test_strip_rf_from_region_block(self) -> None:
        raw = "Удары по линии фронта.\n\nЗаключение по интересам РФ:\n1. Пункт"
        self.assertNotIn("Заключение", strip_rf_conclusion_from_text(raw))

    def test_strip_rf_from_region_block_inline(self) -> None:
        raw = (
            "президент США Д.Трамп заявил о прогрессе. "
            "Заключение по интересам РФ: 1. Пункт один."
        )
        cleaned = strip_rf_conclusion_from_text(raw)
        self.assertNotIn("Заключение", cleaned)
        self.assertIn("Трамп", cleaned)

    def test_ukraine_block_rejects_mali_paragraph(self) -> None:
        pool = [{"thesis": "Удары ВСУ в Харьковской области.", "news_id": "a"}]
        para = "От Африканского корпуса сообщается о базировании в Мали."
        self.assertFalse(paragraph_allowed_in_block(para, "ukraine_line", pool))

    def test_lifestyle_excluded(self) -> None:
        item = {
            "thesis": "Ультрафиолетовое излучение вызывает ожоги летом.",
            "significance_1_10": 5,
        }
        self.assertFalse(event_military_political_eligible(item, "other_world", mode="daily"))

    def test_lexicon_apprehended(self) -> None:
        raw = "Suspects were apprehended during the operation."
        polished = polish_block_prose(raw, "middle_east", [{"thesis": raw}])
        self.assertNotIn("apprehended", polished.lower())

    def test_rf_inversion_rejected(self) -> None:
        bad = (
            "Швейцарский арбитраж признал Газпром ответственным за контракт — "
            "правовая позиция в пользу российских интересов."
        )
        self.assertTrue(has_semantic_inversion(bad))
        ok, text, alerts = validate_rf_conclusion(bad, [])
        self.assertFalse(ok)
        self.assertEqual(text, "")
        self.assertIn("rf_conclusion_semantic_inversion", alerts)

    def test_dedupe_block_heading(self) -> None:
        raw = "Азия\n\nАзия\n\nВ Китае произошла авария."
        out = dedupe_block_heading(raw, "Азия")
        self.assertFalse(out.startswith("Азия\n\nАзия"))

    def test_strip_discourse_connector(self) -> None:
        raw = "При этом российские телеканалы показали кадры."
        out = strip_leading_discourse_connectors(raw)
        self.assertTrue(out.startswith("Российские"))
        self.assertTrue(intro_opener_valid(out))

    def test_header_format_msk(self) -> None:
        hdr = format_digest_publication_header(as_of_utc="2026-05-24T03:06:42+00:00")
        self.assertIn("мая", hdr["as_of_msk"])
        self.assertIn("06.06", hdr["as_of_msk"])
        self.assertIn("ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", hdr["header_line"])

    def test_block_structure_adds_bridge(self) -> None:
        raw = "Удары по линии фронта продолжаются.\n\nЗафиксированы новые обстрелы."
        with unittest.mock.patch.dict(os.environ, {"DIGEST_BRIDGES_ENABLED": "1"}):
            out = structure_block_prose(
                raw,
                "ukraine_line",
                [{"thesis": "Удары по линии фронта.", "news_id": "a"}],
                next_block_label="Ближний Восток",
            )
        self.assertIn("Ближний Восток", out)
        self.assertNotIn("При этом", out.split("\n\n")[0][:12])

    def test_polish_intro_removes_connectors(self) -> None:
        raw = (
            "При этом на линии фронта зафиксированы удары по позициям противника.\n\n"
            "В то же время на Ближнем Востоке стороны заявили о готовности к перемирию."
        )
        out = polish_intro_overture(raw)
        self.assertFalse(out.startswith("При этом"))
        self.assertIn("\n\n", out)


if __name__ == "__main__":
    unittest.main()
