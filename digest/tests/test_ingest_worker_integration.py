#!/usr/bin/env python3
"""Интеграционный smoke: ingest worker → evidence (без полного каталога)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

_INTEGRATION = os.getenv("HERMES_DIGEST_INTEGRATION", "").strip() == "1"
_NOW = datetime.now(timezone.utc).isoformat()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(_INTEGRATION, "set HERMES_DIGEST_INTEGRATION=1 to run")
class IngestWorkerIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runtime = Path(self.tmp.name)
        os.environ["HERMES_DIGEST_INGEST_QUEUE"] = "1"
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        os.environ["HERMES_DIGEST_INGEST_BATCH"] = "10"
        os.environ["HERMES_DIGEST_INGEST_MAX_BATCHES"] = "20"
        os.environ["HERMES_DIGEST_ENABLE_EMBEDDING"] = "0"
        os.environ["HERMES_LLM_SELECTION_ENABLED"] = "0"

        self.iq = _load("ingest_queue", SCRIPTS / "ingest_queue.py")
        self.iw = _load("ingest_worker", SCRIPTS / "ingest_worker.py")
        self.iq.RUNTIME_DIR = runtime
        self.iq.INGEST_QUEUE_FILE = runtime / "ingest_queue.jsonl"
        self.iq.INGEST_STATE_FILE = runtime / "ingest_queue_state.json"
        self.iq.INGEST_STAGING_FILE = runtime / "ingest_staging_latest.jsonl"
        self.iq.INGEST_CANDIDATES_FILE = runtime / "ingest_candidates_latest.jsonl"
        self.iw.INGEST_STAGING_FILE = self.iq.INGEST_STAGING_FILE
        self.iw.INGEST_CANDIDATES_FILE = self.iq.INGEST_CANDIDATES_FILE

        spec = importlib.util.spec_from_file_location("collect_sources", SCRIPTS / "collect_sources.py")
        assert spec and spec.loader
        self.cs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.cs)
        self.cs.RUNTIME_DIR = runtime
        self.cs.EVIDENCE_FILE = runtime / "evidence_table_latest.json"
        self.cs.VECTOR_METRICS_FILE = runtime / "vector_metrics_latest.json"
        self.cs.HYBRID_CANARY_FILE = runtime / "hybrid_canary_latest.json"
        self.cs.VECTOR_THRESHOLDS_STATE_FILE = runtime / "vector_thresholds_state.json"
        self.cs.BASELINE_METRICS_FILE = runtime / "baseline_metrics.json"

    def test_worker_to_evidence_file(self) -> None:
        items = [
            {
                "title": "Интеграция фронт",
                "link": f"https://int.example/{i}",
                "body": "операция войска",
                "published_at": _NOW,
            }
            for i in range(3)
        ]
        self.iq.enqueue_items("rss", "int", items)
        run_profile = {"window_hours": 48, "report_type": "daily"}

        def _fake_hydrate(candidates: list, budget: float) -> tuple[list, dict]:
            return candidates, {"status": "mock"}

        with patch.object(self.cs, "hydrate_candidates_full_text", _fake_hydrate):
            worker_result = self.iw.run_ingest_worker_pass(run_profile)
            rss = {"items": []}
            table = self.cs.build_evidence_table_merged(
                rss,
                run_profile,
                worker_result.get("candidates") or [],
                worker_filter_metrics=worker_result.get("filter_metrics"),
            )
        self.assertEqual(worker_result.get("pending_left"), 0)
        self.assertTrue(self.cs.EVIDENCE_FILE.is_file())
        data = json.loads(self.cs.EVIDENCE_FILE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(data.get("events_total", 0), 0)
        self.assertIsInstance(table, dict)


if __name__ == "__main__":
    unittest.main()
