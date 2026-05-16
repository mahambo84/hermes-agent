#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

INGEST_PATH = Path("/home/maksim/.hermes/digest/scripts/ingest_queue.py")
spec = importlib.util.spec_from_file_location("ingest_queue", INGEST_PATH)
iq = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(iq)


class IngestQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        iq.RUNTIME_DIR = root
        iq.INGEST_QUEUE_FILE = root / "ingest_queue.jsonl"
        iq.INGEST_STATE_FILE = root / "ingest_queue_state.json"
        os.environ["HERMES_DIGEST_INGEST_QUEUE"] = "1"

    def test_enqueue_audit_mode_no_fake_drain(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "audit"
        n = iq.enqueue_items("rss", "feed1", [{"title": "a", "link": "https://a"}])
        self.assertEqual(n, 1)
        drained = iq.drain_pending_batch(max_items=10)
        self.assertEqual(drained.get("phase"), "audit_only")
        self.assertEqual(drained.get("drained"), 0)
        self.assertEqual(iq.queue_stats()["pending"], 1)


if __name__ == "__main__":
    unittest.main()
