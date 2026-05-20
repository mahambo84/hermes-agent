#!/usr/bin/env python3
"""Ingress-level seen index: skip re-fetch/LLM for URLs already in evidence cache."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
RUNTIME_DIR = HERMES_HOME / "digest" / "runtime"
CACHE_FILE = RUNTIME_DIR / "event_cache.json"
SEEN_URLS_FILE = RUNTIME_DIR / "ingress_seen_urls.json"

DEFAULT_TTL_HOURS = float(os.getenv("HERMES_INGRESS_SEEN_TTL_HOURS", "16") or "16")


def skip_seen_enabled() -> bool:
    raw = os.getenv("HERMES_INGRESS_SKIP_SEEN", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts or not str(ts).strip():
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def normalize_url(url: str | None) -> str:
    return " ".join((url or "").strip().split()).lower()


def _ttl_hours() -> float:
    try:
        val = float(os.getenv("HERMES_INGRESS_SEEN_TTL_HOURS", str(DEFAULT_TTL_HOURS)))
        return max(1.0, val)
    except (TypeError, ValueError):
        return DEFAULT_TTL_HOURS


def load_seen_index() -> dict[str, dict[str, Any]]:
    """URL -> {last_seen_at, title, fingerprint, published_at}."""
    index: dict[str, dict[str, Any]] = {}
    if SEEN_URLS_FILE.is_file():
        try:
            raw = json.loads(SEEN_URLS_FILE.read_text(encoding="utf-8"))
            for url, meta in (raw.get("by_url") or {}).items():
                if isinstance(meta, dict):
                    index[normalize_url(url)] = meta
        except (json.JSONDecodeError, OSError):
            pass
    if not CACHE_FILE.is_file():
        return index
    try:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return index
    for fp, meta in (cache.get("seen_fingerprints") or {}).items():
        if not isinstance(meta, dict):
            continue
        url = normalize_url(meta.get("source_url") or meta.get("url") or "")
        if not url:
            continue
        row = index.setdefault(url, {})
        row.setdefault("fingerprint", fp)
        row.setdefault("last_seen_at", meta.get("last_seen_at"))
        row.setdefault("title", meta.get("title"))
    return index


def save_seen_index(index: dict[str, dict[str, Any]]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "by_url": {url: meta for url, meta in index.items() if url},
    }
    SEEN_URLS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def is_significant_update(
    meta: dict[str, Any] | None,
    *,
    published_at: str | None,
    title: str | None,
) -> bool:
    """True when the same URL should be processed again despite prior seen."""
    if not meta:
        return False
    prev_pub = _parse_utc(meta.get("published_at"))
    new_pub = _parse_utc(published_at)
    if prev_pub and new_pub and new_pub > prev_pub:
        return True
    prev_title = " ".join(str(meta.get("title") or "").split()).lower()
    new_title = " ".join(str(title or "").split()).lower()
    if prev_title and new_title and prev_title != new_title:
        return True
    return False


def is_seen(
    url: str | None,
    *,
    published_at: str | None = None,
    title: str | None = None,
    index: dict[str, dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> bool:
    if not skip_seen_enabled():
        return False
    norm = normalize_url(url)
    if not norm:
        return False
    idx = index if index is not None else load_seen_index()
    meta = idx.get(norm)
    if not meta:
        return False
    if is_significant_update(meta, published_at=published_at, title=title):
        return False
    last = _parse_utc(meta.get("last_seen_at"))
    if last is None:
        return False
    now_dt = now or datetime.now(timezone.utc)
    return (now_dt - last) <= timedelta(hours=_ttl_hours())


def record_item_seen(
    index: dict[str, dict[str, Any]],
    *,
    url: str | None,
    fingerprint: str | None = None,
    title: str | None = None,
    published_at: str | None = None,
    now_iso: str | None = None,
) -> None:
    norm = normalize_url(url)
    if not norm:
        return
    index[norm] = {
        "last_seen_at": now_iso or datetime.now(timezone.utc).isoformat(),
        "fingerprint": fingerprint,
        "title": title,
        "published_at": published_at,
    }


def filter_items_by_seen(
    items: list[dict],
    *,
    index: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict], int]:
    """Drop RSS-like items whose link was seen recently."""
    if not skip_seen_enabled():
        return items, 0
    idx = index if index is not None else load_seen_index()
    kept: list[dict] = []
    skipped = 0
    for item in items or []:
        link = item.get("link") or item.get("source_url")
        if is_seen(link, published_at=item.get("published_at"), title=item.get("title"), index=idx):
            skipped += 1
            continue
        kept.append(item)
    return kept, skipped


def filter_candidates_by_seen(
    candidates: list[dict],
    *,
    index: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict], int]:
    if not skip_seen_enabled():
        return candidates, 0
    idx = index if index is not None else load_seen_index()
    kept: list[dict] = []
    skipped = 0
    for cand in candidates or []:
        url = cand.get("source_url") or cand.get("source_url_original")
        if is_seen(url, published_at=cand.get("published_at"), title=cand.get("title"), index=idx):
            skipped += 1
            continue
        kept.append(cand)
    return kept, skipped
