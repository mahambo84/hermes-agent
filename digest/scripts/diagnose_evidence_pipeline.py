#!/usr/bin/env python3
"""Краткая диагностика: почему merge/X не даёт ev_cluster_*."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERMES = Path(__file__).resolve().parents[2]
RUNTIME = HERMES / "digest" / "runtime"
COLLECT = HERMES / "digest" / "scripts" / "collect_sources.py"


def _load_cs():
    spec = importlib.util.spec_from_file_location("collect_sources", COLLECT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["collect_sources"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--x-batch", type=Path, default=RUNTIME / "x_social_browser_batch_test_latest.json")
    args = parser.parse_args()
    cs = _load_cs()

    ev_path = RUNTIME / "evidence_table_latest.json"
    vec_path = RUNTIME / "vector_metrics_latest.json"
    if ev_path.is_file():
        ev = json.loads(ev_path.read_text(encoding="utf-8"))
        print("evidence_table:", ev.get("events_total"), "events", ev.get("generated_at_utc", "")[:19])
        hf = ev.get("hybrid_filter") or {}
        print(
            "  hybrid include/review/exclude:",
            hf.get("prefilter_include"),
            hf.get("prefilter_review"),
            hf.get("prefilter_exclude"),
        )
        print("  filtered_by_prefilter:", ev.get("filtered_by_prefilter"))
        print("  filtered_by_llm:", ev.get("filtered_by_llm"))
    if vec_path.is_file():
        vm = json.loads(vec_path.read_text(encoding="utf-8"))
        print(
            "vector_metrics: in",
            vm.get("events_input"),
            "after_llm",
            vm.get("events_after_llm_gate"),
            "out",
            vm.get("events_output"),
            "dup_rate",
            vm.get("thresholds_after_update", {}).get("last_observed_duplicate_rate"),
        )

    if args.x_batch.is_file():
        snap = json.loads(args.x_batch.read_text(encoding="utf-8"))
        items = snap.get("items") or []
        kw = cs.load_dynamic_keywords()
        inc = rev = exc = 0
        for it in items[:100]:
            h = cs.compute_hybrid_relevance(
                item={"title": cs.sanitize_x_post_text(it.get("title", ""), status_link=it.get("link", "")),
                      "body": it.get("body", ""),
                      "source_feed": it.get("feed", "")},
                dynamic_keywords=kw,
                embedding_boost=0.0,
            )
            if h["decision"] == "include":
                inc += 1
            elif h["decision"] == "review":
                rev += 1
            else:
                exc += 1
        print(f"x_sample_hybrid (n=100, sanitized): include={inc} review={rev} exclude={exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
