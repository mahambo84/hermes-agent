#!/usr/bin/env python3
"""Собрать digest/sources_operational_full.yaml без type=website и manual."""

from __future__ import annotations

import copy
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1]
MASTER = BASE / "sources.yaml"
OUT = BASE / "sources_operational_full.yaml"
CATALOG_KEY = "source_catalog"
KEEP_TYPES = frozenset({"rss", "telegram", "social_browser", "aggregator"})


def main() -> int:
    if not MASTER.is_file():
        print(f"Missing {MASTER}", file=sys.stderr)
        return 2
    loaded = yaml.safe_load(MASTER.read_text(encoding="utf-8")) or {}
    catalog = loaded.get(CATALOG_KEY) or loaded.get("source_catalog_merged") or []
    kept = [
        e for e in catalog
        if isinstance(e, dict) and (e.get("type") or "").lower() in KEEP_TYPES
    ]
    counts = Counter((e.get("type") or "").lower() for e in kept)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    out_doc = copy.deepcopy(loaded)
    out_doc["description"] = (
        "Операционный полный каталог: RSS + Telegram + X + aggregators (без websites)"
    )
    meta = dict(out_doc.get("metadata") or {})
    meta.update(
        {
            "last_updated": f"{stamp} operational_full",
            "total_sources": len(kept),
            "rss_feeds": counts.get("rss", 0),
            "telegram_open_channels": counts.get("telegram", 0),
            "websites": 0,
            "social_browser": counts.get("social_browser", 0),
            "aggregators": counts.get("aggregator", 0),
            "manual_intake": 0,
        }
    )
    changes = list(meta.get("metadata_changes") or [])
    changes.insert(
        0,
        {
            "date": stamp[:10],
            "action": "operational_full_no_websites",
            "totals": dict(counts),
            "reason": "Architect: websites (136) отложены; боевой прогон 3",
        },
    )
    meta["metadata_changes"] = changes
    out_doc["metadata"] = meta
    out_doc[CATALOG_KEY] = kept
    if "source_catalog_merged" in out_doc:
        out_doc["source_catalog_merged"] = kept
    OUT.write_text(
        yaml.dump(out_doc, allow_unicode=True, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    print(f"Wrote {OUT} entries={len(kept)} types={dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
