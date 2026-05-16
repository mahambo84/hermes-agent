#!/usr/bin/env python3
"""Audit bookmarks HTML vs source_catalog; import missing entries; emit acceptance matrix."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import yaml

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
SOURCES_FILE = HERMES_HOME / "digest" / "sources.yaml"
BOOKMARKS_DEFAULT = Path("/home/maksim/hermes/materials/bookmarks_15.05.2026.html")
RUNTIME_DIR = HERMES_HOME / "digest" / "runtime"
MATRIX_FILE = RUNTIME_DIR / "source_acceptance_matrix.json"
AUDIT_FILE = RUNTIME_DIR / "bookmark_catalog_audit.json"

SKIP_TYPES = frozenset({"tool", "exclude", "search"})
X_HOSTS = frozenset({"x.com", "twitter.com", "mobile.x.com"})

RELIEFWEB_ENTRY = {
    "id": "reliefweb_updates",
    "name": "ReliefWeb Updates",
    "url": "https://reliefweb.int/updates/rss.xml",
    "base_url": "https://reliefweb.int",
    "type": "rss",
    "region": "Global/Humanitarian",
    "direction": "official",
    "class": "C2",
    "access_profile": "open",
    "collection_mode": "rss",
    "fallback_mode": "vpn_first",
    "fetch_profile": "flaresolverr",
    "geo_profile": "global",
    "early_signal": True,
    "historical_usage": 0.5,
    "verification_success": 0.5,
    "notes": "OCHA ReliefWeb RSS; geo/VPN when blocked",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    p = urlparse(u)
    host = (p.netloc or "").lower().replace("www.", "")
    path = (p.path or "").rstrip("/") or "/"
    return urlunparse((p.scheme or "https", host, path, "", "", ""))


def _slug_host(host: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", host.lower()).strip("_")[:48]


def _parse_bookmarks_html(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    items: list[dict] = []
    for m in re.finditer(r'<DT><A HREF="([^"]+)"[^>]*>([^<]*)</A>', text):
        items.append({"url": m.group(1).strip(), "title": m.group(2).strip()})
    return items


def _load_matrix_rows() -> dict[str, dict]:
    if not MATRIX_FILE.is_file():
        return {}
    data = json.loads(MATRIX_FILE.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for row in data.get("rows") or []:
        url = _norm_url(row.get("url", ""))
        if url:
            out[url] = row
    return out


def classify_url(url: str, matrix_row: dict | None = None) -> tuple[str, str, dict]:
    """Return (type, fetch_profile, extra_fields)."""
    if matrix_row and matrix_row.get("proposed_type") and matrix_row["proposed_type"] not in SKIP_TYPES:
        ptype = matrix_row["proposed_type"]
        profile = matrix_row.get("fetch_profile") or ""
        region = matrix_row.get("region") or "Global"
    else:
        ptype, profile, region = "", "", "Global"

    p = urlparse(url)
    host = (p.netloc or "").lower().replace("www.", "")

    if "t.me" in host:
        m = re.search(r"/s/([^/?]+)", p.path or "")
        handle = m.group(1) if m else (p.path or "").strip("/").split("/")[0]
        return (
            "telegram",
            profile or "mtproto",
            {
                "telegram_handle": f"@{handle}" if handle and not handle.startswith("@") else handle,
                "collection_mode": "telegram",
                "region": region or "Global",
            },
        )
    if host in X_HOSTS:
        return (
            "social_browser",
            profile or "playwright_stealth",
            {
                "platform": "x",
                "storage_state_key": "x_com",
                "collection_mode": "http",
                "region": region or "Global",
            },
        )
    if "newsnow.co.uk" in host or "dahab.pro" in host:
        return (
            "aggregator",
            profile or "playwright_stealth",
            {"collection_mode": "http", "region": region or "Global"},
        )
    if ptype == "rss" or (p.path or "").endswith(("/feed", "/feed/", ".xml", "/rss", "/rss.xml")):
        return (
            "rss",
            profile or "static_http",
            {"collection_mode": "rss", "region": region or "Global"},
        )
    return (
        ptype or "website",
        profile or "playwright_stealth",
        {"collection_mode": "http", "region": region or "Global"},
    )


def propose_id(url: str, stype: str, matrix_row: dict | None) -> str:
    if matrix_row and matrix_row.get("catalog_id"):
        return matrix_row["catalog_id"]
    p = urlparse(url)
    host = (p.netloc or "").lower().replace("www.", "")
    if "t.me" in host:
        m = re.search(r"/s/([^/?]+)", p.path or "")
        h = m.group(1) if m else "channel"
        return f"tg_bm_{re.sub(r'[^a-z0-9_]', '_', h.lower())[:40]}"
    if host in X_HOSTS:
        user = (p.path or "").strip("/").split("/")[0] or "user"
        return f"x_bm_{re.sub(r'[^a-z0-9_]', '_', user.lower())[:40]}"
    if stype == "aggregator":
        return f"agg_bm_{_slug_host(host)}"
    return f"bm_{_slug_host(host)}"


def build_catalog_entry(url: str, title: str, matrix_row: dict | None) -> dict | None:
    if matrix_row and (matrix_row.get("excluded") or matrix_row.get("proposed_type") in SKIP_TYPES):
        return None
    if url.startswith(("chrome://", "about:", "javascript:")):
        return None

    stype, fetch_profile, extra = classify_url(url, matrix_row)
    entry_id = propose_id(url, stype, matrix_row)
    name = (title or entry_id).strip()[:120] or entry_id

    entry: dict = {
        "id": entry_id,
        "name": name,
        "url": url.split("?")[0] if stype == "social_browser" else url,
        "type": stype,
        "region": extra.get("region", "Global"),
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "fallback_mode": "vpn_first",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
    }
    if fetch_profile:
        entry["fetch_profile"] = fetch_profile
    entry.update({k: v for k, v in extra.items() if k not in entry})
    if stype == "rss" and (entry.get("url") or "").startswith("/"):
        base = (matrix_row or {}).get("base_url") or f"https://{urlparse(url).netloc}"
        entry["base_url"] = base.rstrip("/")
    if stype == "telegram":
        entry["access_profile"] = entry.get("access_profile", "open")
    return entry


def index_catalog(catalog: list[dict]) -> tuple[dict[str, dict], set[str], set[str]]:
    by_url: dict[str, dict] = {}
    ids: set[str] = set()
    handles: set[str] = set()
    for e in catalog:
        if not isinstance(e, dict):
            continue
        u = _norm_url(e.get("url", ""))
        if u:
            by_url[u] = e
        ids.add(e.get("id", ""))
        h = (e.get("telegram_handle") or "").lstrip("@").lower()
        if h:
            handles.add(h)
        if e.get("url") and "t.me" in e.get("url", ""):
            m = re.search(r"/s/([^/?]+)", e["url"])
            if m:
                handles.add(m.group(1).lower())
    return by_url, ids, handles


def dedupe_catalog(catalog: list[dict]) -> list[dict]:
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    seen_handles: set[str] = set()
    clean: list[dict] = []
    for e in catalog:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        eid = e["id"]
        if eid in seen_ids:
            continue
        url = _norm_url(e.get("url", ""))
        if url and url in seen_urls:
            continue
        h = (e.get("telegram_handle") or "").lstrip("@").lower()
        if not h and e.get("url") and "t.me" in e.get("url", ""):
            m = re.search(r"/s/([^/?]+)", e.get("url", ""))
            h = m.group(1).lower() if m else ""
        if h and h in seen_handles and eid.startswith("tg_bm_"):
            continue
        seen_ids.add(eid)
        if url:
            seen_urls.add(url)
        if h:
            seen_handles.add(h)
        clean.append(e)
    return clean


def update_metadata(data: dict, catalog: list[dict], added_ids: list[str]) -> None:
    meta = data.setdefault("metadata", {})
    by_type = Counter((e.get("type") or "unknown").lower() for e in catalog)
    meta["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S+03:00")
    meta["total_sources"] = len(catalog)
    meta["by_type"] = dict(by_type)
    meta["rss_feeds"] = by_type.get("rss", 0)
    meta["websites"] = by_type.get("website", 0)
    meta.setdefault("telegram_open_channels", by_type.get("telegram", 0))
    changes = meta.setdefault("metadata_changes", [])
    if not isinstance(changes, list):
        changes = []
        meta["metadata_changes"] = changes
    changes.append(
        {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "action": "merged_bookmarks_202605",
            "added_count": len(added_ids),
            "added_ids_sample": added_ids[:20],
            "reason": "Merged digest-ready bookmarks (~188) into source_catalog for full pipeline coverage",
        }
    )


def run_audit(bookmarks_path: Path) -> dict:
    bookmarks = _parse_bookmarks_html(bookmarks_path)
    matrix = _load_matrix_rows()
    data = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
    catalog = data.get("source_catalog") or []
    by_url, ids, handles = index_catalog(catalog)

    to_add: list[dict] = []
    for bm in bookmarks:
        url = bm["url"]
        row = matrix.get(_norm_url(url))
        if row and (row.get("excluded") or row.get("proposed_type") in SKIP_TYPES):
            continue
        if _norm_url(url) in by_url:
            continue
        entry = build_catalog_entry(url, bm["title"], row)
        if not entry:
            continue
        if entry["id"] in ids:
            entry["id"] = f"{entry['id']}_bm"
        to_add.append(entry)

    audit = {
        "generated_at_utc": _now_iso(),
        "bookmarks": len(bookmarks),
        "catalog_before": len(catalog),
        "to_add": len(to_add),
        "new_ids": [e["id"] for e in to_add],
        "by_type": dict(Counter(e.get("type") for e in to_add)),
    }
    AUDIT_FILE.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return audit


def run_import(bookmarks_path: Path, dry_run: bool = False) -> dict:
    bookmarks = _parse_bookmarks_html(bookmarks_path)
    matrix = _load_matrix_rows()
    data = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
    catalog = list(data.get("source_catalog") or [])
    by_url, ids, handles = index_catalog(catalog)
    added_ids: list[str] = []

    for bm in bookmarks:
        url = bm["url"]
        row = matrix.get(_norm_url(url))
        if row and (row.get("excluded") or row.get("proposed_type") in SKIP_TYPES):
            continue
        if _norm_url(url) in by_url:
            continue
        entry = build_catalog_entry(url, bm["title"], row)
        if not entry:
            continue
        eid = entry["id"]
        while eid in ids:
            eid = f"{eid}_2"
            entry["id"] = eid
        h = (entry.get("telegram_handle") or "").lstrip("@").lower()
        if h and h in handles and eid.startswith("tg_bm_"):
            continue
        catalog.append(entry)
        ids.add(eid)
        if _norm_url(entry.get("url", "")):
            by_url[_norm_url(entry["url"])] = entry
        if h:
            handles.add(h)
        added_ids.append(eid)

    if "reliefweb_updates" not in ids:
        catalog.append(dict(RELIEFWEB_ENTRY))
        added_ids.append("reliefweb_updates")

    catalog = dedupe_catalog(catalog)
    update_metadata(data, catalog, added_ids)
    data["source_catalog"] = catalog
    data.pop("source_catalog_merged", None)

    result = {
        "catalog_after": len(catalog),
        "added": len(added_ids),
        "added_ids": added_ids,
        "by_type": dict(Counter((e.get("type") or "?").lower() for e in catalog)),
    }

    if dry_run:
        return result

    backup = SOURCES_FILE.with_suffix(f".yaml.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    shutil.copy2(SOURCES_FILE, backup)
    SOURCES_FILE.write_text(
        yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )
    run_audit(bookmarks_path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Bookmark → sources.yaml migration")
    parser.add_argument("--bookmarks", type=Path, default=BOOKMARKS_DEFAULT)
    parser.add_argument("--audit", action="store_true", help="Audit only, write bookmark_catalog_audit.json")
    parser.add_argument("--import", dest="do_import", action="store_true", help="Import missing into sources.yaml")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.bookmarks.is_file():
        print(f"Bookmarks file not found: {args.bookmarks}", flush=True)
        return 1

    if args.do_import:
        result = run_import(args.bookmarks, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    audit = run_audit(args.bookmarks)
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
