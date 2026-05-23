#!/usr/bin/env python3
"""Tests for digest_region_classifier."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_region_classifier import (  # noqa: E402
    classify_primary_region,
    group_by_region,
)


class DigestRegionClassifierTests(unittest.TestCase):
    def test_ukraine(self) -> None:
        item = {"thesis": "В Харьковской области дрон-атака повредила инфраструктуру", "title": ""}
        self.assertEqual(classify_primary_region(item), "ukraine_line")

    def test_middle_east_syria(self) -> None:
        item = {
            "thesis": "Специальный посланник ООН по Сирии разместил заявление о геополитике",
            "title": "",
        }
        self.assertEqual(classify_primary_region(item), "middle_east")

    def test_europe_moldova_imf(self) -> None:
        item = {
            "thesis": "Международный валютный фонд заявил о новой программе с Молдовой",
            "title": "",
        }
        self.assertEqual(classify_primary_region(item), "europe")

    def test_un_sc_thesis_prefers_ukraine(self) -> None:
        item = {
            "thesis": "Постпред Небензя на Совбезе ООН представил материалы по удару ВСУ в Старобельске.",
            "title": "",
        }
        self.assertEqual(classify_primary_region(item), "ukraine_line")

    def test_group_by_region(self) -> None:
        items = [
            {"news_id": "a", "thesis": "Украина Херсон", "significance_1_10": 8},
            {"news_id": "b", "thesis": "Сирия ООН", "significance_1_10": 5},
        ]
        groups = group_by_region(items, region_ids=["ukraine_line", "middle_east", "europe"])
        self.assertEqual(len(groups["ukraine_line"]), 1)
        self.assertEqual(len(groups["middle_east"]), 1)


if __name__ == "__main__":
    unittest.main()
