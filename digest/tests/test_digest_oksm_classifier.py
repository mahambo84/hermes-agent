#!/usr/bin/env python3
"""Tests for digest_oksm_classifier."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_oksm_classifier import (  # noqa: E402
    OTHER_WORLD_ID,
    classify_publication_block,
    publication_assembly_plan,
)


class DigestOksmClassifierTests(unittest.TestCase):
    def test_overlay_ukraine_line(self) -> None:
        item = {"thesis": "В Харьковской области дрон-атака", "title": ""}
        self.assertEqual(classify_publication_block(item), "ukraine_line")

    def test_overlay_usa_nato(self) -> None:
        item = {"thesis": "USCIS изменил правила грин-карт", "title": ""}
        self.assertEqual(classify_publication_block(item), "usa_nato")

    def test_publication_plan_single_event_macro_own_block(self) -> None:
        groups = {
            "europe": [{"news_id": "e1", "thesis": "Молдова МВФ"}],
            "asia": [{"news_id": "a1", "thesis": "Япония саммит"}],
        }
        order, pools = publication_assembly_plan(groups)
        self.assertIn("europe", order)
        self.assertIn("asia", order)
        self.assertEqual(len(pools.get("europe") or []), 1)
        self.assertEqual(len(pools.get("asia") or []), 1)
        self.assertNotIn(OTHER_WORLD_ID, order)

    def test_moldova_classified_as_europe(self) -> None:
        item = {
            "thesis": (
                "Министр иностранных дел Молдовы отметил риски получения "
                "российского гражданства для жителей Приднестровья."
            ),
            "title": "",
        }
        self.assertEqual(classify_publication_block(item), "europe")

    def test_publication_plan_two_europe_own_block(self) -> None:
        groups = {
            "europe": [
                {"news_id": "e1", "thesis": "Молдова"},
                {"news_id": "e2", "thesis": "Польша"},
            ],
        }
        order, pools = publication_assembly_plan(groups)
        self.assertIn("europe", order)
        self.assertEqual(len(pools.get("europe") or []), 2)

    def test_sudan_classified_africa(self) -> None:
        item = {"thesis": "Судан сталкивается с гуманитарным кризисом и голодом.", "title": ""}
        self.assertEqual(classify_publication_block(item), "africa")

    def test_georgia_classified_europe(self) -> None:
        item = {"thesis": "Прокуратура Грузии сообщила об арестах в Гори.", "title": ""}
        self.assertEqual(classify_publication_block(item), "europe")

    def test_usa_250_bill_overlay(self) -> None:
        item = {
            "thesis": "Администрация президента США требует купюру номиналом 250 долларов с портретом Трампа.",
            "title": "",
        }
        self.assertEqual(classify_publication_block(item), "usa_nato")

    def test_fedorov_ukraine_overlay(self) -> None:
        item = {
            "thesis": "Министр обороны Украины Федоров представил реформу службы в ВСУ.",
            "title": "",
        }
        self.assertEqual(classify_publication_block(item), "ukraine_line")


if __name__ == "__main__":
    unittest.main()
