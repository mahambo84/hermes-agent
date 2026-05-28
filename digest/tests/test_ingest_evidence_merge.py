#!/usr/bin/env python3
"""Unit-тесты merge collect + ingest_worker → evidence."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
COLLECT_PATH = SCRIPTS / "collect_sources.py"

spec = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
assert spec is not None and spec.loader is not None
cs = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SCRIPTS))
spec.loader.exec_module(cs)

_NOW = datetime.now(timezone.utc).isoformat()
_SAMPLE_ITEM = {
    "title": "Военная операция на фронте",
    "link": "https://primary.example/defense/1",
    "body": "Подразделения продолжают наступление на направлении.",
    "feed": "https://primary.example/rss",
    "published_at": _NOW,
}


def _fake_hydrate(
    candidates: list,
    budget: float,
    *,
    catalog_index: dict | None = None,
    ingress_policy: object | None = None,
) -> tuple[list, dict]:
    del budget, catalog_index, ingress_policy
    return candidates, {"status": "mock", "hydrated": len(candidates)}


def _fake_vector_stage(**kwargs: object) -> dict:
    return {
        "enabled": True,
        "ok": True,
        "latency_ms": 1,
        "clustering": {"cluster_of": {}, "duplicate_flags": {}, "neighbors": {}},
    }


def _fake_llm(candidates: list) -> dict:
    decisions = {
        str(c.get("candidate_id")): {"relevance_label": "include", "relevance_score": 0.9}
        for c in candidates
    }
    return {"status": "ok", "decisions": decisions, "metrics": {"mock": True}}


def _fake_hybrid(**kwargs: object) -> dict:
    return {
        "hybrid_score": 5.0,
        "decision": "include",
        "components": {},
        "hits": {},
        "strong_signals": 3,
    }


def _fake_dynamic_keywords(now_dt: object) -> dict:
    return {"status": "ok", "keywords": []}


class IngestEvidenceMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        runtime = Path(self.tmp.name)
        cs.RUNTIME_DIR = runtime
        cs.EVIDENCE_FILE = runtime / "evidence_table_latest.json"
        cs.VECTOR_METRICS_FILE = runtime / "vector_metrics_latest.json"
        cs.HYBRID_CANARY_FILE = runtime / "hybrid_canary_latest.json"
        cs.VECTOR_THRESHOLDS_STATE_FILE = runtime / "vector_thresholds_state.json"
        cs.BASELINE_METRICS_FILE = runtime / "baseline_metrics.json"

    def test_build_candidates_filters_irrelevant(self) -> None:
        items = [
            _SAMPLE_ITEM,
            {
                "title": "Premier League match goals",
                "link": "https://sport.example/match",
                "body": "football soccer goal",
                "feed": "sport",
                "published_at": _NOW,
            },
        ]
        with patch.object(cs, "hydrate_candidates_full_text", _fake_hydrate):
            cands, metrics = cs.build_candidates_from_items(
                items, {"window_hours": 48, "report_type": "daily"}
            )
        self.assertGreaterEqual(metrics["filtered_irrelevant"], 1)
        self.assertEqual(len(cands), 1)

    @patch.object(cs, "save_event_cache", lambda *a, **k: None)
    @patch.object(cs, "load_event_cache", lambda: {"seen_fingerprints": {}, "seen_semantic": {}})
    @patch.object(cs, "load_dynamic_keywords", _fake_dynamic_keywords)
    @patch.object(cs, "compute_hybrid_relevance", _fake_hybrid)
    @patch.object(cs, "run_llm_selection_queue", _fake_llm)
    @patch.object(cs, "run_vector_stage", _fake_vector_stage)
    @patch.object(cs, "hydrate_candidates_full_text", _fake_hydrate)
    @patch.object(cs, "ensure_embedding_stage_dispatch", lambda: {"status": "mock"})
    @patch.object(cs, "update_thresholds_from_real_stats", lambda **k: {})
    def test_build_evidence_table_merged_dedup_candidates(self, *_mocks: object) -> None:
        run_profile = {"window_hours": 48, "report_type": "daily"}
        rss = {"items": [_SAMPLE_ITEM]}
        cands, _ = cs.build_candidates_from_items([_SAMPLE_ITEM], run_profile)
        self.assertEqual(len(cands), 1)
        dup_worker = [dict(cands[0])]
        table = cs.build_evidence_table_merged(
            rss,
            run_profile,
            dup_worker,
            worker_filter_metrics={"batches": 1, "claimed_total": 1, "dedup_skipped": 0},
        )
        self.assertGreaterEqual(table.get("events_total", 0), 1)
        iw_meta = (table.get("ingest_worker") or {}) if isinstance(table, dict) else {}
        self.assertEqual(iw_meta.get("candidates_from_queue"), 1)
        self.assertEqual(iw_meta.get("candidates_merged_total"), 1)
        self.assertTrue(cs.EVIDENCE_FILE.is_file())
        on_disk = json.loads(cs.EVIDENCE_FILE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(on_disk.get("events") or []), 1)


if __name__ == "__main__":
    unittest.main()
