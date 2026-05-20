#!/usr/bin/env python3
"""Merge burst Telegram posts from one channel into a single storyline candidate."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

# * Token stems for military-political storyline grouping (RU morphology-friendly).
_STORYLINE_STEMS = (
    "росси",
    "китай",
    "пекин",
    "москв",
    "украин",
    "путин",
    "си цзин",
    "иран",
    "израил",
    "переговор",
    "заявлен",
    "всу",
    "нато",
    "сша",
    "ближн",
)

_DEFAULT_WINDOW_MIN = 240


def storyline_merge_enabled() -> bool:
    return os.environ.get("HERMES_TELEGRAM_STORYLINE_MERGE", "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_telegram_item(item: dict[str, Any]) -> bool:
    link = str(item.get("link") or item.get("source_url") or "").lower()
    feed = str(item.get("feed") or item.get("source_feed") or "").lower()
    return "t.me/" in link or "t.me/" in feed


def _feed_key(item: dict[str, Any]) -> str:
    feed = str(item.get("feed") or item.get("source_feed") or "").lower()
    link = str(item.get("link") or item.get("source_url") or "").lower()
    m = re.search(r"t\.me/([^/]+)", feed) or re.search(r"t\.me/([^/]+)", link)
    return m.group(1) if m else feed or "unknown"


def _storyline_hits(text: str) -> set[str]:
    low = (text or "").lower()
    return {stem for stem in _STORYLINE_STEMS if stem in low}


def _merge_bodies(items: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for it in sorted(items, key=lambda x: str(x.get("published_at") or "")):
        chunk = str(it.get("body") or it.get("title") or "").strip()
        if not chunk or chunk in seen:
            continue
        seen.add(chunk)
        parts.append(chunk)
    return "\n\n".join(parts)


def merge_telegram_storyline_bursts(
    candidates: list[dict[str, Any]],
    *,
    window_minutes: int | None = None,
    min_shared_stems: int | None = None,
    min_group_size: int = 2,
) -> tuple[list[dict[str, Any]], int]:
    """Group TG posts from one handle within a time window that share geopolitical stems."""
    if not storyline_merge_enabled() or not candidates:
        return candidates, 0

    window_min = window_minutes
    if window_min is None:
        try:
            window_min = int(os.environ.get("HERMES_TELEGRAM_STORYLINE_WINDOW_MIN", str(_DEFAULT_WINDOW_MIN)))
        except ValueError:
            window_min = _DEFAULT_WINDOW_MIN
    window = timedelta(minutes=max(30, window_min))
    if min_shared_stems is None:
        try:
            min_shared_stems = int(os.environ.get("HERMES_TG_STORYLINE_MIN_STEMS", "1"))
        except ValueError:
            min_shared_stems = 1
    burst_by_feed = os.environ.get("HERMES_TG_BURST_BY_FEED", "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    tg_rows = [c for c in candidates if _is_telegram_item(c)]
    other = [c for c in candidates if not _is_telegram_item(c)]
    if len(tg_rows) < min_group_size:
        return candidates, 0

    by_feed: dict[str, list[dict[str, Any]]] = {}
    for row in tg_rows:
        by_feed.setdefault(_feed_key(row), []).append(row)

    merged_rows: list[dict[str, Any]] = []
    merged_groups = 0

    for _feed, rows in by_feed.items():
        rows.sort(key=lambda x: _parse_dt(x.get("published_at")) or datetime.min.replace(tzinfo=timezone.utc))
        used: set[int] = set()
        for i, anchor in enumerate(rows):
            if i in used:
                continue
            anchor_dt = _parse_dt(anchor.get("published_at"))
            if anchor_dt is None:
                continue
            anchor_hits = _storyline_hits(
                f"{anchor.get('title', '')} {anchor.get('body', '')}"
            )
            group = [anchor]
            used.add(i)
            for j in range(i + 1, len(rows)):
                if j in used:
                    continue
                peer = rows[j]
                peer_dt = _parse_dt(peer.get("published_at"))
                if peer_dt is None or peer_dt - anchor_dt > window:
                    break
                peer_hits = _storyline_hits(f"{peer.get('title', '')} {peer.get('body', '')}")
                merge_ok = len(anchor_hits & peer_hits) >= min_shared_stems
                if burst_by_feed and len(anchor_hits) >= 1 and len(peer_hits) >= 1:
                    merge_ok = True
                if merge_ok:
                    group.append(peer)
                    used.add(j)
            if len(group) < min_group_size:
                continue
            primary = max(group, key=lambda x: len(str(x.get("body") or "")))
            links = []
            for g in group:
                url = str(g.get("link") or g.get("source_url") or "").strip()
                if url and url not in links:
                    links.append(url)
            combined = dict(primary)
            combined["body"] = _merge_bodies(group)
            combined["title"] = str(primary.get("title") or group[0].get("title") or "").strip()
            combined["storyline_merge"] = {
                "group_size": len(group),
                "source_urls": links,
                "feed": _feed_key(primary),
            }
            if links:
                combined["link"] = links[-1]
                combined["source_url"] = links[-1]
            merged_rows.append(combined)
            merged_groups += 1

        for i, row in enumerate(rows):
            if i not in used:
                merged_rows.append(row)

    out = other + merged_rows
    return out, merged_groups
