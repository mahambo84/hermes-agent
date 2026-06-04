"""Tests for cron publish gate cross_region soft-degrade."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from digest_publish_gate import (  # noqa: E402
    apply_cron_gate_soft_degrade,
    needs_cron_gate_soft_degrade,
    validate_blocks_payload,
)
from digest_text_linter import lint_block  # noqa: E402


class DigestPublishGateCrossRegionTests(unittest.TestCase):
    def test_middle_east_ballistic_missiles_not_cross_region(self) -> None:
        block = {
            "id": "middle_east",
            "digest_text": (
                "Иран ночью атаковал Кувейт баллистическими ракетами и беспилотниками. "
                "В международном аэропорту Кувейта один человек погиб."
            ),
        }
        alerts = lint_block(block)
        self.assertFalse(any(a.startswith("cross_region:") for a in alerts))

    def test_middle_east_china_still_cross_region(self) -> None:
        block = {
            "id": "middle_east",
            "digest_text": (
                "Китай провёл испытания на стартовой площадке на восточном побережье. "
                "Региональная обстановка остаётся напряжённой."
            ),
        }
        alerts = lint_block(block)
        self.assertTrue(any(a.startswith("cross_region:") for a in alerts))

    def test_ballistic_middle_east_passes_publish_gate(self) -> None:
        payload = {
            "status": "degraded",
            "intro_overture": {
                "digest_text": "Основными поводами стали:\n— Украина: событие.\n— Ближний Восток: другое.",
            },
            "blocks": [
                {
                    "id": "middle_east",
                    "digest_text": (
                        "Иран атаковал Кувейт баллистическими ракетами. " + "Детали. " * 15
                    ),
                    "sources_ok": True,
                },
            ],
            "rf_conclusion": {"digest_text": "Заключение по интересам РФ " * 10},
        }
        ok, errors = validate_blocks_payload(payload)
        self.assertTrue(ok)
        self.assertFalse(any(e.startswith("cross_region:") for e in errors))

    def test_gate_soft_drops_cross_region_block_keeps_ukraine(self) -> None:
        prev = os.environ.get("DIGEST_CRON_GATE_SOFT")
        os.environ["DIGEST_CRON_GATE_SOFT"] = "1"
        try:
            payload = {
                "status": "degraded",
                "intro_overture": {
                    "digest_text": "Основными поводами стали:\n— Украина: событие.\n— Ближний Восток: другое.",
                },
                "blocks": [
                    {
                        "id": "ukraine_line",
                        "digest_text": "Текст по Украине " * 20,
                        "sources_ok": True,
                    },
                    {
                        "id": "middle_east",
                        "digest_text": (
                            "Китай провёл испытания на стартовой площадке. " + "Детали. " * 15
                        ),
                        "sources_ok": True,
                    },
                ],
                "rf_conclusion": {
                    "digest_text": "Заключение по интересам РФ " * 10,
                },
            }
            ok, errors = validate_blocks_payload(payload)
            self.assertTrue(any(e.startswith("cross_region:") for e in errors))
            self.assertTrue(needs_cron_gate_soft_degrade(errors))
            degraded, hard = apply_cron_gate_soft_degrade(payload, errors)
            self.assertEqual(hard, [])
            ids = [b["id"] for b in degraded.get("blocks") or []]
            self.assertIn("ukraine_line", ids)
            self.assertNotIn("middle_east", ids)
        finally:
            if prev is None:
                os.environ.pop("DIGEST_CRON_GATE_SOFT", None)
            else:
                os.environ["DIGEST_CRON_GATE_SOFT"] = prev


if __name__ == "__main__":
    unittest.main()
