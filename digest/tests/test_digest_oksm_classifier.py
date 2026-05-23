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

    def test_publication_plan_singles_to_other_world(self) -> None:
        groups = {
            "europe": [{"news_id": "e1", "thesis": "Молдова МВФ"}],
            "asia": [{"news_id": "a1", "thesis": "Япония саммит"}],
        }
        order, pools = publication_assembly_plan(groups)
        self.assertIn(OTHER_WORLD_ID, order)
        other_items = pools.get(OTHER_WORLD_ID) or []
        ids = {str(x.get("news_id")) for x in other_items}
        self.assertIn("e1", ids)
        self.assertIn("a1", ids)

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


if __name__ == "__main__":
    unittest.main()
