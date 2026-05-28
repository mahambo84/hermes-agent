#!/usr/bin/env python3
"""Fixture-driven quality contracts from digest/quality_corpus/tests."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
CORPUS_TESTS = Path(__file__).resolve().parents[1] / "quality_corpus" / "tests"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import finalize_blocks_payload, polish_block_prose  # noqa: E402
from digest_publish_gate import validate_blocks_payload  # noqa: E402
from digest_rules_registry import (  # noqa: E402
    composition_rules_version,
    document_quality_policy,
    foreign_reaction_layout_policy,
    phrase_equivalences,
    replace_rules_pairs,
    rules_hash,
)


class DigestQualityContractTests(unittest.TestCase):
    def test_rules_registry_loaded(self) -> None:
        from digest_rules_registry import load_rules_document  # noqa: E402

        load_rules_document.cache_clear()
        self.assertEqual(composition_rules_version(), "v11")
        self.assertTrue(len(rules_hash()) >= 8)
        self.assertTrue(document_quality_policy().get("mission_tasks"))
        self.assertTrue(foreign_reaction_layout_policy().get("actor_buckets"))
        self.assertGreaterEqual(len(phrase_equivalences()), 5)
        self.assertGreaterEqual(len(replace_rules_pairs()), 5)

    def test_may28_evening_contract(self) -> None:
        path = CORPUS_TESTS / "may28_evening_contract.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        inp = spec.get("input") or {}
        payload = {
            "status": "degraded",
            "generated_at_utc": "2026-05-28T17:00:00+00:00",
            "header": {"generated_at_utc": "2026-05-28T17:00:00+00:00"},
            "intro_overture": inp.get("intro_overture") or {},
            "blocks": inp.get("blocks") or [],
            "rf_conclusion": inp.get("rf_conclusion") or {},
        }
        payload = finalize_blocks_payload(payload)
        expectations = spec.get("after_polish") or {}
        for block in payload.get("blocks") or []:
            rid = str(block.get("id") or "")
            exp = expectations.get(rid) or {}
            text = str(block.get("digest_text") or "")
            for needle in exp.get("must_contain") or []:
                self.assertIn(needle, text, msg=f"{rid} missing {needle}")
            for forbidden in exp.get("must_not_contain") or []:
                self.assertNotIn(forbidden, text, msg=f"{rid} has {forbidden}")
        rf_exp = expectations.get("rf_conclusion") or {}
        rf_text = str((payload.get("rf_conclusion") or {}).get("digest_text") or "")
        for forbidden in rf_exp.get("must_not_contain") or []:
            self.assertNotIn(forbidden, rf_text)

    def test_publish_gate_rejects_cjk(self) -> None:
        payload = {
            "blocks": [
                {
                    "id": "africa",
                    "digest_text": "Подтверждено 8 случаев, 246疑似 случаев и 80疑似 смертей.",
                }
            ],
            "intro_overture": {"digest_text": "Основными поводами стали:\n\n— Африка: эбола."},
            "rf_conclusion": {"digest_text": "Для интересов РФ выпуск фиксирует риски."},
        }
        ok, errors = validate_blocks_payload(payload)
        self.assertFalse(ok)
        self.assertTrue(any("cjk" in e for e in errors))

    def test_corpus_bad_paragraph_not_publishable(self) -> None:
        bad = (
            Path(__file__).resolve().parents[1]
            / "quality_corpus"
            / "bad"
            / "ukraine_line"
            / "shoigu_asia_pacific.txt"
        ).read_text(encoding="utf-8")
        out = polish_block_prose(bad, "ukraine_line", [{"thesis": bad, "significance_1_10": 8}])
        self.assertNotIn("Азиатско-Тихоокеан", out)


if __name__ == "__main__":
    unittest.main()
