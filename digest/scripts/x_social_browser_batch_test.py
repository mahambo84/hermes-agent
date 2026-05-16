#!/usr/bin/env python3
"""Batch test all X (social_browser) sources from sources.yaml."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
SOURCES = HERMES / "digest" / "sources.yaml"
RUNTIME = HERMES / "digest" / "runtime"
COLLECT = HERMES / "digest" / "scripts" / "collect_sources.py"
OUT = RUNTIME / "x_social_browser_batch_test_latest.json"

SPEC = importlib.util.spec_from_file_location("collect_sources", COLLECT)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {COLLECT}")
cs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-sec", type=float, default=1500.0)
    args = parser.parse_args()

    cat = yaml.safe_load(SOURCES.read_text(encoding="utf-8")) or {}
    entries = [
        e
        for e in cat.get("source_catalog", [])
        if (e.get("type") or "").lower() == "social_browser"
        and (e.get("platform") or "x").lower() == "x"
    ]
    entries.sort(key=lambda e: e.get("id") or "")
    snap = cs.collect_social_browser_snapshot(entries, args.budget_sec)
    ok_count = sum(1 for p in snap.get("per_source", []) if (p.get("items_count") or 0) > 0)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "channels_total": len(entries),
        "budget_sec": args.budget_sec,
        **snap,
        "ok_channels": ok_count,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"channels": len(entries), "ok": ok_count, "out": str(OUT)}, ensure_ascii=False))
    return 0 if ok_count >= max(1, len(entries) - 2) else 1


if __name__ == "__main__":
    raise SystemExit(main())
