#!/usr/bin/env python3
"""Tests for v10 assessment rules post-processing."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_assessment_rules import (  # noqa: E402
    polish_assessment_item,
    resolve_content_mode,
)
from digest_rules_registry import assessment_hints_path, thesis_forbidden  # noqa: E402


class DigestAssessmentRulesTests(unittest.TestCase):
    def test_resolve_content_mode_from_style_profile(self) -> None:
        self.assertEqual(
            resolve_content_mode({"style_profile": "official_statement"}),
            "official_statements",
        )
        self.assertEqual(
            resolve_content_mode({"style_profile": "media_analytic"}),
            "media_analytics",
        )

    def test_polish_terminology_bpla(self) -> None:
        item = polish_assessment_item({"thesis": "Применялись БПЛА против целей.", "style_profile": "media_analytic"})
        self.assertIn("БпЛА", item["thesis"])
        self.assertNotIn("БПЛА", item["thesis"])
        self.assertNotRegex(item["thesis"], r"\bБЛА\b")
        self.assertEqual(item["content_mode"], "media_analytics")
        self.assertIn("rules_version", item)

    def test_thesis_forbidden_event_linked(self) -> None:
        forbidden, pid = thesis_forbidden("Событие связано с эскалацией на границе.")
        self.assertTrue(forbidden)
        self.assertIsNotNone(pid)

    def test_prose_forbid_flag_on_item(self) -> None:
        item = polish_assessment_item({"thesis": "Событие связано с конфликтом."})
        self.assertTrue(item.get("prose_forbid_hit"))

    def test_assessment_hints_paths_exist(self) -> None:
        for mode in ("media_analytics", "official_statements", "digest_brief"):
            p = assessment_hints_path(mode)
            self.assertIsNotNone(p, msg=mode)


if __name__ == "__main__":
    unittest.main()
