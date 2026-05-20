#!/usr/bin/env python3
"""Удаляет legacy cluster_* ключи из digest/runtime/event_cache.json."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES = Path(__file__).resolve().parents[2]
CACHE_FILE = HERMES / "digest" / "runtime" / "event_cache.json"


def prune_seen_semantic(seen_semantic: dict) -> tuple[dict, int]:
    removed = sum(1 for k in seen_semantic if str(k).startswith("cluster_"))
    pruned = {k: v for k, v in seen_semantic.items() if not str(k).startswith("cluster_")}
    return pruned, removed


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune legacy cluster_* keys from event cache.")
    parser.add_argument("--dry-run", action="store_true", help="Only report counts, do not write.")
    args = parser.parse_args()
    if not CACHE_FILE.is_file():
        print(f"Missing cache: {CACHE_FILE}", file=sys.stderr)
        return 2
    data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    seen = data.get("seen_semantic") if isinstance(data.get("seen_semantic"), dict) else {}
    pruned, removed = prune_seen_semantic(seen)
    print(f"seen_semantic before={len(seen)} removed_cluster_keys={removed} after={len(pruned)}")
    if args.dry_run:
        return 0
    data["seen_semantic"] = pruned
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {CACHE_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
