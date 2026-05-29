#!/usr/bin/env python3
"""Round-trip tests for publication lexicon replacements."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import apply_publication_lexicon  # noqa: E402


class LexiconRoundtripTests(unittest.TestCase):
    def test_replace_on_fone(self) -> None:
        raw = "На фоне напряженной обстановки в рамках визита."
        out = apply_publication_lexicon(raw)
        self.assertNotIn("на фоне", out.lower())
        self.assertIn("в условиях", out.lower())

    def test_terminology_bpla(self) -> None:
        out = apply_publication_lexicon("Использовали БПЛА.")
        self.assertIn("БпЛА", out)
        out2 = apply_publication_lexicon("Использовали БЛА.")
        self.assertIn("БпЛА", out2)

    def test_bpla_does_not_break_oblast(self) -> None:
        out = apply_publication_lexicon("В Запорожской области российские войска.")
        self.assertIn("области", out.lower())
        self.assertNotIn("оБпЛА", out)
        self.assertNotIn("БпЛАст", out)

    def test_military_context_narashchivanie(self) -> None:
        with_mil = apply_publication_lexicon("Наращивание военного присутствия у границы группировки войск.")
        self.assertIn("усиление группировки войск", with_mil.lower())
        without_mil = apply_publication_lexicon("Наращивание военного присутствия в культуре.")
        self.assertIn("наращивание", without_mil.lower())


if __name__ == "__main__":
    unittest.main()
