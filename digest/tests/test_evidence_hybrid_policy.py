#!/usr/bin/env python3
"""Evidence pipeline policy: primary survives LLM exclude when hybrid is high."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path("/home/maksim/.hermes/digest/scripts")
sys.path.insert(0, str(SCRIPTS))

COLLECT_PATH = SCRIPTS / "collect_sources.py"
SPEC = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
collect_sources = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules["collect_sources"] = collect_sources
SPEC.loader.exec_module(collect_sources)


class EvidenceHybridPolicyTests(unittest.TestCase):
  @mock.patch.object(collect_sources, "save_event_cache")
  @mock.patch.object(collect_sources, "load_event_cache")
  @mock.patch.object(collect_sources, "compute_hybrid_relevance")
  @mock.patch.object(collect_sources, "run_llm_selection_queue")
  @mock.patch.object(collect_sources, "run_vector_stage")
  @mock.patch.object(collect_sources, "load_dynamic_keywords")
  @mock.patch.object(collect_sources, "load_vector_thresholds_state")
  @mock.patch.object(collect_sources, "ensure_embedding_stage_dispatch")
  def test_primary_not_dropped_on_llm_exclude(
    self,
    _dispatch: mock.MagicMock,
    _thr: mock.MagicMock,
    _kw: mock.MagicMock,
    vector_stage: mock.MagicMock,
    llm_queue: mock.MagicMock,
    hybrid_fn: mock.MagicMock,
    load_cache: mock.MagicMock,
    _save: mock.MagicMock,
  ) -> None:
    load_cache.return_value = {"seen_fingerprints": {}, "seen_semantic": {}}
    hybrid_fn.return_value = {
      "hybrid_score": 2.2,
      "decision": "review",
      "components": {},
      "hits": {},
      "strong_signals": 2,
    }
    _dispatch.return_value = {"stage_env_passed": True}
    _thr.return_value = {"threshold_dup": 0.94, "threshold_update": 0.86}
    _kw.return_value = {"status": "ok", "keywords": [], "keywords_map": {}}
    vector_stage.return_value = {
      "enabled": True,
      "ok": True,
      "clustering": {"cluster_of": {}, "duplicate_flags": {}, "neighbors": {}},
    }
    cid = "cand_primary_1"
    llm_queue.return_value = {
      "status": "ok",
      "decisions": {cid: {"relevance_label": "exclude"}},
      "metrics": {},
    }
    candidates = [
      {
        "candidate_id": cid,
        "title": "Strike near border",
        "body": "military",
        "source_url": "https://reuters.com/a",
        "source_feed": "reuters",
        "published_at": "Sun, 17 May 2026 12:00:00 GMT",
        "fingerprint": cid,
        "semantic_key": "sk1",
        "semantic_strength": 2,
        "source_role": "primary",
        "clickthrough_verified": False,
        "keyword_relevance_score": 3,
        "hybrid_relevance_score": 2.0,
        "hybrid_decision_prefilter": "review",
      }
    ]
    table = collect_sources.build_evidence_table_from_candidates(
      candidates,
      {"report_type": "daily", "window_hours": 48},
      filter_metrics={},
    )
    self.assertGreaterEqual(table.get("events_total", 0), 1)


if __name__ == "__main__":
  unittest.main()
