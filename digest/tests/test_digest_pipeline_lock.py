"""Tests for digest pipeline flock helpers."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import digest_pipeline_lock as dpl  # noqa: E402


class DigestPipelineLockTests(unittest.TestCase):
    def test_lock_enabled_default(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HERMES_DIGEST_PIPELINE_LOCK", None)
            self.assertTrue(dpl.lock_enabled())

    def test_lock_disabled_by_env(self) -> None:
        with patch.dict(os.environ, {"HERMES_DIGEST_PIPELINE_LOCK": "0"}):
            self.assertFalse(dpl.lock_enabled())

    def test_acquire_when_disabled(self) -> None:
        with patch.dict(os.environ, {"HERMES_DIGEST_PIPELINE_LOCK": "0"}):
            with dpl.acquire_pipeline_lock("daily") as acquired:
                self.assertTrue(acquired)

    def test_second_acquire_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            locks = home / "digest" / "runtime" / "locks"
            locks.mkdir(parents=True)
            env = {
                "HERMES_HOME": str(home),
                "HERMES_DIGEST_PIPELINE_LOCK": "1",
            }
            with patch.dict(os.environ, env, clear=False):
                with dpl.acquire_pipeline_lock("daily") as first:
                    self.assertTrue(first)
                    with dpl.acquire_pipeline_lock("daily") as second:
                        self.assertFalse(second)

    def test_locked_message_contains_marker(self) -> None:
        msg = dpl.format_locked_message(slot_label="17:30", mode="daily")
        self.assertIn(dpl.LOCK_MARKER, msg)


if __name__ == "__main__":
    unittest.main()
