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
    _delegate_timeout_sec,
    _event_delegate_profile,
    _read_payload_from_item_files,
    _use_event_delegate_subprocess,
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


class TestDelegateTimeoutPolicy(unittest.TestCase):
    def test_event_profile_mapping(self) -> None:
        self.assertEqual(_event_delegate_profile("event_editor"), "digesteditor")
        self.assertEqual(_event_delegate_profile("event_author"), "digestassembler")

    def test_timeout_from_env(self) -> None:
        import os

        prev_a = os.environ.get("DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC")
        prev_b = os.environ.get("DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC")
        try:
            os.environ.pop("DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC", None)
            os.environ["DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC"] = "900"
            self.assertEqual(_delegate_timeout_sec(), 900)
        finally:
            if prev_a is None:
                os.environ.pop("DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC", None)
            else:
                os.environ["DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC"] = prev_a
            if prev_b is None:
                os.environ.pop("DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC", None)
            else:
                os.environ["DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC"] = prev_b

    def test_subprocess_default_on(self) -> None:
        import os

        prev = os.environ.get("DIGEST_EVENT_DELEGATE_SUBPROCESS")
        try:
            os.environ.pop("DIGEST_EVENT_DELEGATE_SUBPROCESS", None)
            self.assertTrue(_use_event_delegate_subprocess())
            os.environ["DIGEST_EVENT_DELEGATE_SUBPROCESS"] = "0"
            self.assertFalse(_use_event_delegate_subprocess())
        finally:
            if prev is None:
                os.environ.pop("DIGEST_EVENT_DELEGATE_SUBPROCESS", None)
            else:
                os.environ["DIGEST_EVENT_DELEGATE_SUBPROCESS"] = prev


if __name__ == "__main__":
    unittest.main()
