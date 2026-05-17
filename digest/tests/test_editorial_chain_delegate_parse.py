#!/usr/bin/env python3
"""Unit tests for digest_delegate_parse."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_delegate_parse import (  # noqa: E402
    delegate_stage_meta,
    extract_narrative_from_delegate,
    parse_delegate_raw,
)


class DelegateParseTests(unittest.TestCase):
    def test_json_payload_text(self) -> None:
        raw = json.dumps(
            {
                "results": [
                    {
                        "status": "completed",
                        "summary": '{"payload":{"text":"Сводка по региону."}}',
                    }
                ]
            },
            ensure_ascii=False,
        )
        text, meta = extract_narrative_from_delegate(raw, min_plaintext_len=10)
        self.assertEqual(text, "Сводка по региону.")
        self.assertEqual(meta.get("delegate_status"), "completed")

    def test_plain_markdown_fallback(self) -> None:
        prose = "В" + ("ОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА\n\n" + "Абзац текста. " * 40)
        raw = json.dumps({"results": [{"status": "completed", "summary": prose}]})
        text, _meta = extract_narrative_from_delegate(raw, min_plaintext_len=200)
        self.assertTrue(text.startswith("ВОЕННО-ПОЛИТИЧЕСКАЯ"))

    def test_top_level_error(self) -> None:
        raw = json.dumps({"error": "spawn paused"})
        text, meta = extract_narrative_from_delegate(raw)
        self.assertEqual(text, "")
        self.assertEqual(meta.get("delegate_status"), "failed")

    def test_failed_result_status(self) -> None:
        raw = json.dumps(
            {
                "results": [
                    {"status": "failed", "summary": "", "error": "timeout"},
                ]
            }
        )
        text, meta = extract_narrative_from_delegate(raw)
        self.assertEqual(text, "")
        self.assertEqual(meta.get("delegate_status"), "failed")

    def test_json_fence_in_summary(self) -> None:
        summary = 'Вот результат:\n```json\n{"payload":{"text":"Текст из fence."}}\n```'
        raw = json.dumps({"results": [{"status": "completed", "summary": summary}]})
        text, _meta = extract_narrative_from_delegate(raw, min_plaintext_len=5)
        self.assertEqual(text, "Текст из fence.")

    def test_delegate_stage_meta_chars(self) -> None:
        raw = json.dumps(
            {"results": [{"status": "completed", "summary": '{"payload":{"text":"x"}}'}]}
        )
        meta = delegate_stage_meta(raw)
        self.assertEqual(meta.get("extracted_chars"), 1)


if __name__ == "__main__":
    unittest.main()
