#!/usr/bin/env python3
"""Tests for digest_geopolitical_actors."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_geopolitical_actors import (  # noqa: E402
    annotate_assessments_with_actors,
    classify_geopolitical_actors,
    classify_subject_group,
    primary_actor_group,
    summarize_actors_for_block,
)


class DigestGeopoliticalActorsTests(unittest.TestCase):
    def test_nato_is_opponent(self) -> None:
        matches = classify_geopolitical_actors("НАТО провело учения EFES в Турции")
        groups = {m["subject_group"] for m in matches}
        self.assertIn("opponent", groups)

    def test_brics_is_partner(self) -> None:
        self.assertEqual(primary_actor_group("Саммит БРИКС обсудил торговлю"), "partner")

    def test_un_is_neutral(self) -> None:
        group, _ = classify_subject_group("Заседание ООН по Ближнему Востоку", "")
        self.assertEqual(group, "neutral")

    def test_summarize_block_actors(self) -> None:
        events = annotate_assessments_with_actors(
            [
                {"news_id": "a", "thesis": "США объявили о новых санкциях", "significance_1_10": 8},
                {"news_id": "b", "thesis": "Китай поддержал инициативу", "significance_1_10": 7},
            ]
        )
        summary = summarize_actors_for_block(events)
        self.assertIn("противники", summary.lower())
        self.assertIn("партн", summary.lower())


if __name__ == "__main__":
    unittest.main()
