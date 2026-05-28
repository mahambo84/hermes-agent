#!/usr/bin/env python3
"""Tests for assessment pre-route and region classification."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_assessment_routing import apply_assessment_pre_route  # noqa: E402
from digest_region_classifier import classify_primary_region  # noqa: E402


class DigestRegionRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        from digest_rules_registry import load_rules_document  # noqa: E402

        load_rules_document.cache_clear()

    def test_shoigu_atr_routed_to_asia(self) -> None:
        item = {
            "news_id": "ev_shoigu",
            "thesis": (
                "Секретарь Совбеза России Сергей Шойгу допустил возможность появления "
                "ядерного оружия в Азиатско-Тихоокеанском регионе на фоне милитаризации Японии."
            ),
            "significance_1_10": 7,
        }
        out = apply_assessment_pre_route([item])[0]
        self.assertEqual(out.get("primary_region"), "asia")
        self.assertIn("indo_pacific", out.get("geo_tags") or [])

    def test_moldova_domestic_soft_class(self) -> None:
        item = {
            "news_id": "ev_moldova",
            "thesis": "В Молдове рекордное число учащихся получат оценку «10» на бакалауреате.",
            "significance_1_10": 5,
        }
        out = apply_assessment_pre_route([item])[0]
        self.assertEqual(out.get("topic_class"), "domestic_soft")

    def test_kallas_stays_europe(self) -> None:
        item = {
            "news_id": "ev_kallas",
            "thesis": (
                "Глава внешнеполитической службы ЕС Кая Каллас высказала позицию о недопущении "
                "присутствия российских войск в Грузии и Молдове."
            ),
            "significance_1_10": 8,
        }
        out = apply_assessment_pre_route([item])[0]
        self.assertNotEqual(out.get("topic_class"), "domestic_soft")
        self.assertEqual(classify_primary_region(item), "europe")


if __name__ == "__main__":
    unittest.main()
