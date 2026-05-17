#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for delegate JSON parsing and role payload validation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from digest_delegate_parse import parse_json_from_summary  # noqa: E402
from digest_hermes_delegation import (  # noqa: E402
    _read_payload_from_item_files,
    _validate_role_payload,
    _role_stage_status,
)


class TestParseJsonFromSummary(unittest.TestCase):
    def test_fence_json(self) -> None:
        summary = 'Done.\n```json\n{"payload":{"title":"T","citations":[{"source_url":"https://x"}]}}\n```'
        parsed = parse_json_from_summary(summary)
        self.assertEqual(parsed["payload"]["title"], "T")

    def test_empty_summary(self) -> None:
        self.assertEqual(parse_json_from_summary(""), {})


class TestRolePayloadValidation(unittest.TestCase):
    def test_author_valid(self) -> None:
        payload = {"title": "A", "citations": [{"source_url": "https://a"}]}
        self.assertTrue(_validate_role_payload("event_author", payload))

    def test_author_empty(self) -> None:
        self.assertFalse(_validate_role_payload("event_author", {}))
        self.assertEqual(_role_stage_status("event_author", {}, "completed"), "error")

    def test_read_author_from_event_out_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            item_dir = Path(tmp)
            payload = {
                "payload": {
                    "title": "From file",
                    "thesis": "x",
                    "source_url": "https://example.com",
                    "citations": [{"source_url": "https://example.com"}],
                }
            }
            (item_dir / "event_out.json").write_text(json.dumps(payload), encoding="utf-8")
            got = _read_payload_from_item_files(item_dir, "event_author")
            self.assertEqual(got.get("title"), "From file")


if __name__ == "__main__":
    unittest.main()
