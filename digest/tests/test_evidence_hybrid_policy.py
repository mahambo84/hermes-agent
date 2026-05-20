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
  def test_primary_not_dropped_on_llm_exclude(self) -> None:
    cid = "cand_primary_1"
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
    patchers: list[mock._patch] = []
    try:
      patchers.append(mock.patch("ingress_seen.skip_seen_enabled", return_value=False))
      patchers.append(mock.patch.object(collect_sources, "save_event_cache"))
      patchers.append(mock.patch.object(collect_sources, "load_event_cache"))
      patchers.append(mock.patch.object(collect_sources, "compute_hybrid_relevance"))
      patchers.append(mock.patch.object(collect_sources, "run_llm_selection_queue"))
      patchers.append(mock.patch.object(collect_sources, "run_vector_stage"))
      patchers.append(mock.patch.object(collect_sources, "load_dynamic_keywords"))
      patchers.append(mock.patch.object(collect_sources, "load_vector_thresholds_state"))
      patchers.append(mock.patch.object(collect_sources, "ensure_embedding_stage_dispatch"))
      patchers.append(mock.patch.object(collect_sources, "update_thresholds_from_real_stats"))
      patchers.append(mock.patch.object(collect_sources, "EVIDENCE_FILE"))
      patchers.append(mock.patch.object(collect_sources, "VECTOR_METRICS_FILE"))
      started = [p.start() for p in patchers]
      (
        _skip,
        _save,
        load_cache_m,
        hybrid_fn,
        llm_queue,
        vector_stage,
        _kw,
        _thr,
        _dispatch,
        update_thresholds,
        _ev,
        _vec,
      ) = started
      update_thresholds.return_value = {"threshold_dup": 0.94, "threshold_update": 0.86}
      load_cache_m.return_value = {"seen_fingerprints": {}, "seen_semantic": {}}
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
      llm_queue.return_value = {
        "status": "ok",
        "decisions": {cid: {"relevance_label": "exclude"}},
        "metrics": {},
      }
      table = collect_sources.build_evidence_table_from_candidates(
        candidates,
        {"report_type": "daily", "window_hours": 48},
        filter_metrics={},
      )
      self.assertGreaterEqual(table.get("events_total", 0), 1)
    finally:
      for p in reversed(patchers):
        p.stop()

  def test_vector_cluster_id_not_used_as_semantic_key(self) -> None:
    cid = "cand_x_1"
    patchers: list[mock._patch] = []
    try:
      patchers.append(mock.patch("ingress_seen.skip_seen_enabled", return_value=False))
      patchers.append(mock.patch.object(collect_sources, "save_event_cache"))
      patchers.append(mock.patch.object(collect_sources, "load_event_cache"))
      patchers.append(mock.patch.object(collect_sources, "compute_hybrid_relevance"))
      patchers.append(mock.patch.object(collect_sources, "run_llm_selection_queue"))
      patchers.append(mock.patch.object(collect_sources, "run_vector_stage"))
      patchers.append(mock.patch.object(collect_sources, "load_dynamic_keywords"))
      patchers.append(mock.patch.object(collect_sources, "load_vector_thresholds_state"))
      patchers.append(mock.patch.object(collect_sources, "ensure_embedding_stage_dispatch"))
      patchers.append(mock.patch.object(collect_sources, "update_thresholds_from_real_stats"))
      patchers.append(mock.patch.object(collect_sources, "EVIDENCE_FILE"))
      patchers.append(mock.patch.object(collect_sources, "VECTOR_METRICS_FILE"))
      started = [p.start() for p in patchers]
      (
        _skip,
        _save,
        load_cache_m,
        hybrid_fn,
        llm_queue,
        vector_stage,
        _kw,
        _thr,
        _dispatch,
        update_thresholds,
        _ev,
        _vec,
      ) = started
      update_thresholds.return_value = {"threshold_dup": 0.94, "threshold_update": 0.86}
      load_cache_m.return_value = {
        "seen_fingerprints": {},
        "seen_semantic": {
          "cluster_99": {"last_seen_at": "2026-05-20T17:00:00+00:00", "title": "stale"},
        },
      }
      hybrid_fn.return_value = {
        "hybrid_score": 3.0,
        "decision": "include",
        "components": {},
        "hits": {},
        "strong_signals": 3,
      }
      _dispatch.return_value = {"stage_env_passed": True}
      _thr.return_value = {"threshold_dup": 0.94, "threshold_update": 0.86}
      _kw.return_value = {"status": "ok", "keywords": [], "keywords_map": {}}
      vector_stage.return_value = {
        "enabled": True,
        "ok": True,
        "clustering": {
          "cluster_of": {"ev_xst_9001": "cluster_99"},
          "duplicate_flags": {"ev_xst_9001": False},
          "neighbors": {},
        },
      }
      llm_queue.return_value = {"status": "ok", "decisions": {}, "metrics": {}}
      table = collect_sources.build_evidence_table_from_candidates(
        [
          {
            "candidate_id": cid,
            "title": "@CENTCOM 1h status:9001",
            "body": "@CENTCOM 1h status:9001",
            "source_url": "https://x.com/CENTCOM/status/9001",
            "source_feed": "https://x.com/CENTCOM",
            "published_at": "Wed, 20 May 2026 17:00:00 GMT",
            "fingerprint": cid,
            "semantic_key": "xst_9001",
            "semantic_strength": 3,
            "source_role": "primary",
            "clickthrough_verified": False,
            "keyword_relevance_score": 3,
            "hybrid_relevance_score": 3.0,
            "hybrid_decision_prefilter": "include",
          }
        ],
        {"report_type": "daily", "window_hours": 48},
        filter_metrics={},
      )
      self.assertGreaterEqual(table.get("events_total", 0), 1)
      ev = (table.get("events") or [])[0]
      self.assertEqual(ev.get("semantic_key"), "xst_9001")
    finally:
      for p in reversed(patchers):
        p.stop()


if __name__ == "__main__":
  unittest.main()
