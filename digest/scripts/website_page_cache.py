#!/usr/bin/env python3
"""SHA256 cache for website listing HTML to skip re-parse when unchanged."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
CACHE_FILE = HERMES_HOME / "digest" / "runtime" / "website_page_cache.json"
DEFAULT_TTL_HOURS = 24.0


def cache_enabled() -> bool:
    raw = os.getenv("HERMES_WEBSITE_PAGE_CACHE", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _ttl_hours() -> float:
    try:
        return max(1.0, float(os.getenv("HERMES_WEBSITE_PAGE_CACHE_TTL_HOURS", str(DEFAULT_TTL_HOURS))))
    except (TypeError, ValueError):
        return DEFAULT_TTL_HOURS


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def load_cache() -> dict[str, dict[str, Any]]:
    if not CACHE_FILE.is_file():
        return {}
    try:
        raw = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        by_url = raw.get("by_url") or {}
        return {str(k): v for k, v in by_url.items() if isinstance(v, dict)}
    except (json.JSONDecodeError, OSError):
        return {}


def save_cache(by_url: dict[str, dict[str, Any]]) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "by_url": by_url,
    }
    CACHE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def html_sha256(body: bytes | str | None) -> str:
    if body is None:
        return ""
    data = body if isinstance(body, bytes) else str(body).encode("utf-8", errors="replace")
    return hashlib.sha256(data).hexdigest()


def lookup_cached_items(url: str, body: bytes | str | None) -> list[dict] | None:
    """Return cached items when HTML hash matches and entry is within TTL."""
    if not cache_enabled():
        return None
    digest = html_sha256(body)
    if not digest:
        return None
    entry = load_cache().get(url)
    if not entry:
        return None
    if entry.get("sha256") != digest:
        return None
    cached_at = _parse_utc(entry.get("cached_at_utc"))
    if cached_at is None:
        return None
    if datetime.now(timezone.utc) - cached_at > timedelta(hours=_ttl_hours()):
        return None
    items = entry.get("items")
    return items if isinstance(items, list) else None


def store_cached_items(url: str, body: bytes | str | None, items: list[dict]) -> None:
    if not cache_enabled():
        return
    digest = html_sha256(body)
    if not digest:
        return
    by_url = load_cache()
    by_url[url] = {
        "sha256": digest,
        "cached_at_utc": datetime.now(timezone.utc).isoformat(),
        "items": items[:50],
    }
    save_cache(by_url)
