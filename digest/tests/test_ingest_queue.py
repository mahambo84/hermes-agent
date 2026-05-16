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

    def test_enqueue_audit_mode_no_claim(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "audit"
        n = iq.enqueue_items("rss", "feed1", [{"title": "a", "link": "https://a"}])
        self.assertEqual(n, 1)
        claim = iq.claim_pending_batch(max_items=10)
        self.assertEqual(claim.get("phase"), "audit_only")
        self.assertEqual(claim.get("claimed"), 0)
        self.assertEqual(iq.queue_stats()["pending"], 1)

    def test_worker_claim_finalize_processed(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        iq.enqueue_items("rss", "feed1", [{"title": "b", "link": "https://b"}])
        claim = iq.claim_pending_batch(max_items=10)
        self.assertEqual(claim["claimed"], 1)
        iq.finalize_claim(claim["claim_id"], claim["rows"], outcome="processed")
        self.assertEqual(iq.queue_stats()["processed"], 1)
        self.assertEqual(iq.queue_stats()["pending"], 0)

    def test_worker_finalize_failed(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        iq.enqueue_items("rss", "f1", [{"title": "x", "link": "https://fail.test/1"}])
        claim = iq.claim_pending_batch(max_items=5)
        iq.finalize_claim(claim["claim_id"], claim["rows"], outcome="failed", error="boom")
        stats = iq.queue_stats()
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["pending"], 0)

    def test_claim_leaves_processing_until_finalize(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        iq.enqueue_items("rss", "f1", [{"title": "p", "link": "https://proc.test/1"}])
        claim = iq.claim_pending_batch(max_items=5)
        self.assertEqual(claim["claimed"], 1)
        stats = iq.queue_stats()
        self.assertEqual(stats["processing"], 1)
        self.assertEqual(stats["pending"], 0)
        iq.finalize_claim(claim["claim_id"], claim["rows"])
        self.assertEqual(iq.queue_stats()["processing"], 0)

    def test_processed_rows_not_reclaimed(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        iq.enqueue_items("rss", "f1", [{"title": "done", "link": "https://done.test/1"}])
        claim = iq.claim_pending_batch(max_items=5)
        iq.finalize_claim(claim["claim_id"], claim["rows"])
        again = iq.claim_pending_batch(max_items=5)
        self.assertEqual(again["claimed"], 0)

    def test_processed_ids_truncate_smoke(self) -> None:
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        os.environ["HERMES_DIGEST_INGEST_BATCH"] = "5"
        items = [{"title": f"t{i}", "link": f"https://bulk.test/{i}"} for i in range(12)]
        iq.enqueue_items("rss", "bulk", items)
        total_processed = 0
        while True:
            claim = iq.claim_pending_batch(max_items=5)
            if not claim["claimed"]:
                break
            iq.finalize_claim(claim["claim_id"], claim["rows"])
            total_processed += claim["claimed"]
        self.assertEqual(total_processed, 12)
        state = json.loads(iq.INGEST_STATE_FILE.read_text(encoding="utf-8"))
        self.assertLessEqual(len(state.get("processed_ids") or []), 5000)


if __name__ == "__main__":
    unittest.main()
