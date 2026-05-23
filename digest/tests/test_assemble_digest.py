from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/assemble_digest.py")
SPEC = importlib.util.spec_from_file_location("assemble_digest", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
assemble_digest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assemble_digest)


class AssembleDigestTests(unittest.TestCase):
    def test_main_thesis_with_no_items(self) -> None:
        thesis = assemble_digest.build_main_thesis([])
        self.assertIn("не определена", thesis)

    def test_rf_conclusion_mentions_rf_interest(self) -> None:
        items = [{"thesis": "Событие", "significance_1_10": 8}]
        thesis = assemble_digest.build_main_thesis(items)
        conclusion = assemble_digest.build_rf_conclusion(items, thesis)
        self.assertIn("Российской Федерации", conclusion)

    def test_skips_english_thesis(self) -> None:
        items = [
            {
                "thesis": "Russian President Vladimir Putin launched joint exercises.",
                "significance_1_10": 9,
            },
            {
                "thesis": "Президент Белоруссии прокомментировал заявления о конфликте на Украине.",
                "significance_1_10": 8,
            },
        ]
        body = assemble_digest.compose_body(items)
        self.assertIn("Белоруссии", body)
        self.assertNotIn("Russian President", body)

    def test_dedupes_identical_thesis(self) -> None:
        ru = "Президент Белоруссии заявил, что украинским военным дополнительный фронт не нужен."
        items = [
            {"thesis": ru, "significance_1_10": 9},
            {"thesis": ru, "significance_1_10": 7},
        ]
        body = assemble_digest.compose_body(items)
        self.assertEqual(body.count("- "), 1)


if __name__ == "__main__":
    unittest.main()
