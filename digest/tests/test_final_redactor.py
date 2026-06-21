#!/usr/bin/env python3
"""Тесты локальной финальной вычитки (final_redactor) и приоритета её вывода в bundle."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import digest_telegram_bundle as bundle  # noqa: E402
from final_redactor import _resolve_model_id, _validate  # noqa: E402

# * Связный русский абзац достаточной длины, чтобы пройти language-guard.
RU_IN = (
    "Иран объявил о повторном закрытии Ормузского пролива в ответ на израильские удары "
    "по югу Ливана [1]. По мнению Тегерана, действия Израиля нарушают соглашение с "
    "Вашингтоном о прекращении военных действий [2]. Ормузский пролив остаётся ключевым "
    "маршрутом, через который проходит около 20% мирового экспорта нефти."
)
RU_OUT_CLEAN = (
    "Иран заявил о повторном закрытии Ормузского пролива в ответ на израильские удары "
    "по югу Ливана [1]. В Тегеране считают, что действия Израиля нарушают соглашение с "
    "Вашингтоном о прекращении военных действий [2]. Пролив остаётся ключевым маршрутом, "
    "через который проходит порядка 20% мирового экспорта нефти."
)

DRAFT = {"title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА", "generated_at_utc": "2026-06-21T01:48:44+00:00"}


class FinalRedactorValidateTests(unittest.TestCase):
    def test_accepts_clean_edit(self) -> None:
        text_in = f"{DRAFT['title']}\n\n{RU_IN}"
        text_out = f"{DRAFT['title']}\n\n{RU_OUT_CLEAN}"
        ok, alerts = _validate(text_in, text_out, DRAFT, max_chars=10000, min_ratio=0.6)
        self.assertTrue(ok, msg=f"unexpected alerts: {alerts}")
        self.assertEqual(alerts, [])

    def test_rejects_refusal(self) -> None:
        text_out = "Извините, я не могу помочь с этой просьбой."
        ok, alerts = _validate(RU_IN, text_out, DRAFT, max_chars=10000, min_ratio=0.6)
        self.assertFalse(ok)
        self.assertIn("refusal", alerts)

    def test_rejects_too_short(self) -> None:
        ok, alerts = _validate(RU_IN, "Иран закрыл пролив.", DRAFT, max_chars=10000, min_ratio=0.6)
        self.assertFalse(ok)
        self.assertIn("too_short", alerts)

    def test_rejects_title_lost(self) -> None:
        text_in = f"{DRAFT['title']}\n\n{RU_IN}"
        ok, alerts = _validate(text_in, RU_OUT_CLEAN, DRAFT, max_chars=10000, min_ratio=0.6)
        self.assertFalse(ok)
        self.assertIn("title_lost", alerts)

    def test_rejects_citation_loss(self) -> None:
        out_no_cites = RU_OUT_CLEAN.replace("[1]", "").replace("[2]", "")
        ok, alerts = _validate(RU_IN, out_no_cites, DRAFT, max_chars=10000, min_ratio=0.6)
        self.assertFalse(ok)
        self.assertIn("citations_lost", alerts)


class ResolveModelIdTests(unittest.TestCase):
    def test_aliases(self) -> None:
        self.assertEqual(_resolve_model_id("vikhr", "VIK", "QWEN"), "VIK")
        self.assertEqual(_resolve_model_id("qwen_primary", "VIK", "QWEN"), "QWEN")
        self.assertEqual(_resolve_model_id("primary", "VIK", "QWEN"), "QWEN")
        self.assertIsNone(_resolve_model_id("original", "VIK", "QWEN"))
        self.assertEqual(_resolve_model_id("some/literal-id", "VIK", "QWEN"), "some/literal-id")


class BundlePrefersRedactedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._orig = bundle.REDACTED_FILE
        self._tmp = Path(tempfile.mkdtemp()) / "digest_redacted_latest.json"
        bundle.REDACTED_FILE = self._tmp

    def tearDown(self) -> None:
        bundle.REDACTED_FILE = self._orig

    def _write(self, payload: dict) -> None:
        self._tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_prefers_fresh_accepted(self) -> None:
        self._write(
            {
                "accepted": True,
                "final_text": "ОТРЕДАКТИРОВАННЫЙ ТЕКСТ",
                "source_generated_at": DRAFT["generated_at_utc"],
            }
        )
        editorial = {"final_text": "ТЕКСТ РЕДКОЛЛЕГИИ"}
        out = bundle._build_main_text(DRAFT, {}, editorial, {})
        self.assertEqual(out, "ОТРЕДАКТИРОВАННЫЙ ТЕКСТ")

    def test_ignores_stale(self) -> None:
        self._write(
            {
                "accepted": True,
                "final_text": "СТАРЫЙ ОТРЕДАКТИРОВАННЫЙ ТЕКСТ",
                "source_generated_at": "1999-01-01T00:00:00+00:00",
            }
        )
        editorial = {"final_text": "ТЕКСТ РЕДКОЛЛЕГИИ"}
        out = bundle._build_main_text(DRAFT, {}, editorial, {})
        self.assertEqual(out, "ТЕКСТ РЕДКОЛЛЕГИИ")

    def test_ignores_not_accepted(self) -> None:
        self._write(
            {
                "accepted": False,
                "final_text": "ОТКЛОНЁННЫЙ ТЕКСТ",
                "source_generated_at": DRAFT["generated_at_utc"],
            }
        )
        editorial = {"final_text": "ТЕКСТ РЕДКОЛЛЕГИИ"}
        out = bundle._build_main_text(DRAFT, {}, editorial, {})
        self.assertEqual(out, "ТЕКСТ РЕДКОЛЛЕГИИ")


if __name__ == "__main__":
    unittest.main()
