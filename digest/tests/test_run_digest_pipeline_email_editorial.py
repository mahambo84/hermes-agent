from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py")
SPEC = importlib.util.spec_from_file_location("run_digest_pipeline", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
pipeline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pipeline)


class BuildEmailTextEditorialTests(unittest.TestCase):
    def test_prefers_editorial_final_text_over_draft_junk(self) -> None:
        dirty_thesis = "Telegram: View @channel widget junk"
        draft = {
            "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
            "publication_date": "2026-05-16 03:24 UTC",
            "main_thesis": dirty_thesis,
            "rf_conclusion": "черновой вывод",
        }
        assessments = {
            "news_assessments": [
                {
                    "thesis": dirty_thesis,
                    "significance_1_10": 10,
                    "confidence": 0.9,
                    "citations": [],
                }
            ]
        }
        editorial_body = (
            "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА\n"
            "16.05 (мск)\n\n"
            "Нормальный редакционный текст без виджетов."
        )

        with tempfile.TemporaryDirectory() as tmp:
            editorial_path = Path(tmp) / "editorial_chain_latest.json"
            editorial_path.write_text(
                json.dumps({"status": "ok", "final_text": editorial_body}, ensure_ascii=False),
                encoding="utf-8",
            )
            original = pipeline.EDITORIAL_CHAIN_FILE
            try:
                pipeline.EDITORIAL_CHAIN_FILE = editorial_path
                plain, _html = pipeline.build_email_text(draft, assessments, "daily")
            finally:
                pipeline.EDITORIAL_CHAIN_FILE = original

        self.assertIn("Нормальный редакционный текст", plain)
        self.assertNotIn("View @channel", plain)
        self.assertNotIn("Главный тезис:", plain)

    def test_falls_back_to_draft_when_no_editorial(self) -> None:
        draft = {
            "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
            "publication_date": "2026-05-16 03:24 UTC",
            "main_thesis": "Тезис из черновика.",
            "rf_conclusion": "Вывод РФ.",
        }
        with tempfile.TemporaryDirectory() as tmp:
            editorial_path = Path(tmp) / "editorial_chain_latest.json"
            editorial_path.write_text("{}", encoding="utf-8")
            original = pipeline.EDITORIAL_CHAIN_FILE
            try:
                pipeline.EDITORIAL_CHAIN_FILE = editorial_path
                plain, _html = pipeline.build_email_text(draft, {}, "daily")
            finally:
                pipeline.EDITORIAL_CHAIN_FILE = original

        self.assertIn("Главный тезис:", plain)
        self.assertIn("Тезис из черновика.", plain)


if __name__ == "__main__":
    unittest.main()
