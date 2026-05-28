#!/usr/bin/env python3
"""Tests for Syria style policy and terminology integration."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import apply_publication_lexicon  # noqa: E402
from digest_rules_registry import (  # noqa: E402
    apply_terminology_replacements,
    assessment_hints_path,
    composition_rules_version,
    content_modes,
    llm_authoring_policy,
    syria_topic_style_policy,
    syria_thesis_re,
    topic_style_override,
)


class DigestSyriaStyleTests(unittest.TestCase):
    def test_rules_version_v11(self) -> None:
        self.assertEqual(composition_rules_version(), "v11")

    def test_content_modes_general(self) -> None:
        modes = content_modes()
        self.assertIn("media_analytics", modes)
        self.assertIn("official_statements", modes)
        self.assertIn("digest_brief", modes)
        pol = llm_authoring_policy()
        self.assertIn("media_analytics", (pol.get("source_type_to_mode") or {}).values())

    def test_assessment_hints_files_exist(self) -> None:
        for mode in ("media_analytics", "official_statements", "digest_brief"):
            p = assessment_hints_path(mode)
            self.assertIsNotNone(p, msg=mode)
            assert p is not None
            self.assertTrue(p.is_file())

    def test_topic_override_syria(self) -> None:
        ov = topic_style_override("syria")
        self.assertIn("entity_naming", ov)
        self.assertIn("geography_canonical", ov)

    def test_syria_policy_loaded(self) -> None:
        pol = syria_topic_style_policy()
        self.assertIn("media_analytics", pol.get("modes") or {})
        self.assertIn("official_statements", pol.get("modes") or {})
        pat = syria_thesis_re()
        self.assertIsNotNone(pat)
        assert pat is not None
        self.assertTrue(pat.search("В Дамаске прошли переговоры с СДС"))

    def test_terminology_bpla(self) -> None:
        out = apply_terminology_replacements("Применялись БПЛА против целей.")
        self.assertIn("БпЛА", out)
        self.assertNotIn("БПЛА", out)
        self.assertNotRegex(out, r"\bБЛА\b")

    def test_syria_entity_lexicon(self) -> None:
        raw = (
            "Президент США Дональд Трамп заявил о переговорах. "
            "Сирийские демократические силы контролируют сектор. "
            "ИГИЛ атаковал позиции."
        )
        out = apply_publication_lexicon(raw)
        self.assertIn("администрация Д. Трампа", out)
        self.assertIn("Сирийские демократические силы (СДС)", out)
        self.assertIn("ИГИЛ («Исламское государство»)", out)

    def test_syria_filler_rejected_in_policy(self) -> None:
        pol = syria_topic_style_policy()
        media = (pol.get("modes") or {}).get("media_analytics") or {}
        forbid = media.get("forbid_prose_patterns") or []
        self.assertTrue(any("верификации" in str(x) for x in forbid))


if __name__ == "__main__":
    unittest.main()
