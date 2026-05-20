#!/usr/bin/env python3
"""Собрать digest/sources_operational_full.yaml без type=website и manual."""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1]
MASTER = BASE / "sources.yaml"
OUT = BASE / "sources_operational_full.yaml"
KEEP_TYPES = frozenset({"rss", "telegram", "social_browser", "aggregator"})


def _load_entries(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    out: list[dict] = []
    for doc in yaml.safe_load_all(text):
        if isinstance(doc, list):
            out.extend(e for e in doc if isinstance(e, dict) and e.get("id"))
        elif isinstance(doc, dict):
            if doc.get("id"):
                out.append(doc)
            srcs = doc.get("sources")
            if isinstance(srcs, list):
                out.extend(e for e in srcs if isinstance(e, dict) and e.get("id"))
    if out:
        return out
    raw = yaml.safe_load(text)
    if isinstance(raw, list):
        return [e for e in raw if isinstance(e, dict) and e.get("id")]
    if isinstance(raw, dict) and isinstance(raw.get("sources"), list):
        return [e for e in raw["sources"] if isinstance(e, dict) and e.get("id")]
    return []


def main() -> int:
    if not MASTER.is_file():
        print(f"Missing {MASTER}", file=sys.stderr)
        return 2
    all_entries = _load_entries(MASTER)
    kept = [e for e in all_entries if (e.get("type") or "").lower() in KEEP_TYPES]
    counts = Counter((e.get("type") or "").lower() for e in kept)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    header = {
        "version": 4,
        "description": "Операционный полный каталог: RSS + Telegram + X + aggregators (без websites)",
        "metadata": {
            "last_updated": f"{stamp} operational_full",
            "total_sources": len(kept),
            "rss_feeds": counts.get("rss", 0),
            "telegram_open_channels": counts.get("telegram", 0),
            "websites": 0,
            "social_browser": counts.get("social_browser", 0),
            "aggregators": counts.get("aggregator", 0),
            "manual_intake": 0,
            "metadata_changes": [
                {
                    "date": stamp[:10],
                    "action": "operational_full_no_websites",
                    "totals": dict(counts),
                    "reason": "Architect: websites (136) отложены; боевой прогон 3",
                }
            ],
        },
    }
    body = yaml.dump(
        header,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    ).rstrip()
    entries_yaml = yaml.dump(
        kept,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    ).lstrip()
    OUT.write_text(body + "\n" + entries_yaml, encoding="utf-8")
    print(f"Wrote {OUT} entries={len(kept)} types={dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
