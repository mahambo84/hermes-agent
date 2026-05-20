#!/usr/bin/env python3
"""Unittest-обёртки для digest_collect_env (CI без pytest)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

DIGEST_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))

from digest_collect_env import _PROFILE_BUDGETS, apply_collect_env  # noqa: E402


class DigestCollectEnvUnitTests(unittest.TestCase):
    def test_daily_full_quality_timeouts(self) -> None:
        budgets = _PROFILE_BUDGETS["daily_full"]
        self.assertGreaterEqual(int(budgets["DIGEST_COLLECT_TIMEOUT_SEC"]), 5400)
        self.assertGreaterEqual(int(budgets["DIGEST_MULTI_AGENT_TIMEOUT_SEC"]), 3600)
        self.assertEqual(budgets.get("HERMES_DIGEST_WINDOW_HOURS"), "12")

    def test_apply_collect_env_ingest_worker_defaults(self) -> None:
        for key in (
            "HERMES_DIGEST_INGEST_QUEUE",
            "HERMES_DIGEST_INGEST_QUEUE_MODE",
            "HERMES_DIGEST_INGEST_BATCH",
            "HERMES_DIGEST_INGEST_MAX_BATCHES",
        ):
            os.environ.pop(key, None)
        apply_collect_env("daily_full", mode="daily")
        self.assertEqual(os.environ.get("HERMES_DIGEST_INGEST_QUEUE"), "1")
        self.assertEqual(os.environ.get("HERMES_DIGEST_INGEST_QUEUE_MODE"), "worker")
        self.assertGreaterEqual(int(os.environ.get("HERMES_DIGEST_INGEST_BATCH", "0")), 1)
        self.assertGreaterEqual(int(os.environ.get("HERMES_DIGEST_INGEST_MAX_BATCHES", "0")), 1)


if __name__ == "__main__":
    unittest.main()
