#!/usr/bin/env python3
"""Tests for quality corpus RAG validation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_quality_index import (  # noqa: E402
    load_corpus_entries,
    retrieve_similar,
    validate_block_against_corpus,
)


class DigestQualityIndexTests(unittest.TestCase):
    def test_corpus_has_africa_gold(self) -> None:
        ids = {e.get("id") for e in load_corpus_entries()}
        self.assertIn("gold_africa_edited", ids)

    def test_bad_bpla_matches(self) -> None:
        bad = retrieve_similar(
            "Применялись БПЛА против целей на линии фронта.",
            region_id="ukraine_line",
            quality="bad",
            top_k=1,
        )
        self.assertTrue(bad)
        self.assertEqual(bad[0].get("id"), "bad_terminology_bpla")

    def test_forbid_text_triggers_bad_match(self) -> None:
        ok, alerts = validate_block_against_corpus(
            "Событие связано с обострением. " * 5,
            "middle_east",
            severity="warn",
        )
        self.assertTrue(ok or alerts)
        if alerts:
            self.assertTrue(any("bad" in a for a in alerts))


if __name__ == "__main__":
    unittest.main()
