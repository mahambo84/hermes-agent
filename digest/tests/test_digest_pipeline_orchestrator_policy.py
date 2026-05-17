#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for orchestrator author-failure detection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from digest_pipeline_orchestrator import _author_failure  # noqa: E402


class TestAuthorFailure(unittest.TestCase):
    def test_exception_message(self) -> None:
        exc = RuntimeError("strict role empty payload: event_author")
        self.assertTrue(_author_failure(exc, None))

    def test_skipped_author_stage(self) -> None:
        stages = {"event_author": {"status": "skipped", "payload": {}}}
        self.assertTrue(_author_failure(None, stages))

    def test_ok_author(self) -> None:
        stages = {
            "event_author": {
                "status": "ok",
                "payload": {"title": "T", "citations": [{"source_url": "https://x"}]},
            }
        }
        self.assertFalse(_author_failure(None, stages))


if __name__ == "__main__":
    unittest.main()
