#!/usr/bin/env python3
"""Acceptance probe for one or all catalog sources."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import yaml

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
SOURCES_FILE = HERMES / "digest" / "sources.yaml"
RUNTIME_DIR = HERMES / "digest" / "runtime"
MATRIX_FILE = RUNTIME_DIR / "source_acceptance_matrix.json"
COLLECT_PATH = HERMES / "digest" / "scripts" / "collect_sources.py"

SPEC = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load collect_sources module spec from {COLLECT_PATH}")
cs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cs)


def _resolve_probe_url(entry: dict) -> str:
    raw = cs.normalize_text(entry.get("url", ""))
    base = cs.normalize_text(entry.get("base_url", ""))
    if hasattr(cs, "resolve_source_url"):
        return cs.resolve_source_url(raw, base)
    return raw


def _probe_entry(entry: dict) -> dict:
    etype = (entry.get("type") or "").lower()
    url = _resolve_probe_url(entry)
    sid = entry.get("id", "")
    result = {
        "id": sid,
        "url": url,
        "type": etype,
        "probe_at_utc": datetime.now(timezone.utc).isoformat(),
        "reachable": False,
        "items_found": 0,
        "sample_title": "",
        "sample_url": url,
        "error": None,
    }
    try:
        if etype == "rss":
            raw = cs.normalize_text(entry.get("url", ""))
            base = cs.normalize_text(entry.get("base_url", ""))
            feed_url = urljoin(base.rstrip("/") + "/", raw.lstrip("/")) if raw.startswith("/") and base else raw
            ok, resp = cs.http_get(feed_url, timeout_sec=cs.RSS_HTTP_TIMEOUT)
            if ok:
                items = cs.parse_rss_bytes(resp.get("body", b""))[:2]
                result["reachable"] = True
                result["items_found"] = len(items)
                if items:
                    result["sample_title"] = items[0].get("title", "")[:200]
                    result["sample_url"] = items[0].get("link", feed_url)
        elif etype == "telegram":
            handle = cs._infer_telegram_handle(entry)
            channel = {
                "id": entry.get("id"),
                "telegram_handle": handle,
                "name": entry.get("name", ""),
                "class": cs.normalize_text(entry.get("class", "C3")).upper() or "C3",
                "early_signal": bool(entry.get("early_signal")),
            }
            snap = cs.collect_telegram_snapshot([channel], 60.0)
            row = (snap.get("per_source") or [{}])[0]
            result["reachable"] = row.get("status") == "ok"
            result["items_found"] = int(row.get("items_count", 0) or 0)
            result["parsed_items"] = len(row.get("items") or [])
            result["status"] = row.get("status")
            result["fallback_used"] = row.get("fallback_used")
            result["mtproto_error"] = row.get("mtproto_error")
            result["error"] = row.get("error")
        elif etype == "social_browser":
            snap = cs.collect_social_browser_snapshot([entry], 90.0)
            row = (snap.get("per_source") or [{}])[0]
            result["reachable"] = (row.get("items_count") or 0) > 0
            result["items_found"] = row.get("items_count", 0)
            result["session_available"] = snap.get("session_available")
            result["error"] = row.get("error")
            items = []
            for r in snap.get("results", []):
                if r.get("source_id") == sid:
                    items = r.get("items") or []
            if items:
                result["sample_title"] = items[0].get("title", "")[:200]
                result["sample_url"] = items[0].get("link", url)
        elif etype in {"website", "aggregator"}:
            snap = cs.probe_websites([entry], 90.0)
            row = (snap.get("per_source") or [{}])[0]
            result["reachable"] = row.get("status") == "ok"
            result["items_found"] = row.get("items_count", 0)
            result["error"] = row.get("error")
            result["fetch_profile"] = entry.get("fetch_profile")
            for r in snap.get("results") or []:
                if r.get("source_id") == sid:
                    items = r.get("items") or []
                    if items:
                        result["sample_title"] = (items[0].get("title") or "")[:200]
                        result["sample_url"] = items[0].get("link", url)
                    result["status_code"] = r.get("status_code")
                    break
            if not result["items_found"]:
                sc = result.get("status_code")
                if sc and int(sc) >= 400:
                    result["note"] = (
                        f"HTTP {sc}: antibot/WAF (часто Datadome на Reuters) — "
                        "контент через TG @BBCRussian или RSS bbc_world; после collect см. coverage"
                    )
                elif result["reachable"]:
                    result["note"] = (
                        "Страница открылась, но ссылки на статьи не извлечены (JS-homepage)"
                    )
        else:
            ok, resp = cs.http_get(url, timeout_sec=5)
            result["reachable"] = ok
            result["error"] = None if ok else resp.get("error")
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
    return result


def _catalog_telegram_channels(catalog: list[dict]) -> list[dict]:
    channels = []
    for entry in catalog:
        if (entry.get("type") or "").lower() != "telegram":
            continue
        handle = cs._infer_telegram_handle(entry)
        if not handle:
            continue
        source_class = cs.normalize_text(entry.get("class", "C3")).upper() or "C3"
        channels.append(
            {
                "id": entry.get("id"),
                "telegram_handle": handle,
                "name": entry.get("name", ""),
                "class": source_class,
                "early_signal": bool(entry.get("early_signal")),
            }
        )
    return channels


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", help="Probe single source id")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--type", help="Filter catalog by type (e.g. telegram)")
    parser.add_argument(
        "--telegram-batch",
        action="store_true",
        help="Run one collect_telegram_snapshot for all telegram catalog entries",
    )
    parser.add_argument(
        "--telegram-budget",
        type=float,
        default=600.0,
        help="Budget seconds for --telegram-batch (default 600)",
    )
    parser.add_argument("--skip-probe", action="store_true")
    args = parser.parse_args()

    data = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
    catalog = data.get("source_catalog") or []
    if args.type:
        catalog = [e for e in catalog if (e.get("type") or "").lower() == args.type.lower()]
    if args.id:
        catalog = [e for e in catalog if e.get("id") == args.id]
        if not catalog:
            print(f"Unknown id: {args.id}", file=sys.stderr)
            return 1
    elif args.limit > 0:
        catalog = catalog[: args.limit]

    if args.telegram_batch:
        channels = _catalog_telegram_channels(catalog if catalog else data.get("source_catalog") or [])
        snap = cs.collect_telegram_snapshot(channels, args.telegram_budget)
        print(
            json.dumps(
                {
                    "channels": len(channels),
                    "status": snap.get("status"),
                    "budget_exhausted": snap.get("budget_exhausted"),
                    "cutoff_reason": snap.get("cutoff_reason"),
                    "collect_summary": snap.get("collect_summary"),
                    "report_file": str(RUNTIME_DIR / "telegram_collect_report_latest.json"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    matrix: dict = {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "entries": {}}
    if MATRIX_FILE.is_file():
        try:
            matrix = json.loads(MATRIX_FILE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    entries = matrix.setdefault("entries", {})
    if not isinstance(entries, dict):
        entries = {}
        matrix["entries"] = entries

    if args.skip_probe:
        matrix["catalog_total"] = len(data.get("source_catalog") or [])
        MATRIX_FILE.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")
        print("matrix shell rebuilt", len(entries))
        return 0

    for entry in catalog:
        row = _probe_entry(entry)
        entries[entry["id"]] = row
        print(json.dumps(row, ensure_ascii=False))

    matrix["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    matrix["catalog_total"] = len(data.get("source_catalog") or [])
    MATRIX_FILE.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())