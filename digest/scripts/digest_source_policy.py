#!/usr/bin/env python3
"""Политика источников: пометки верификации и propaganda-маркеры."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

POLICY_FILE = Path(__file__).resolve().parent.parent / "source_policy.yaml"


def _load_policy() -> dict[str, Any]:
    if not POLICY_FILE.is_file():
        return {}
    return yaml.safe_load(POLICY_FILE.read_text(encoding="utf-8")) or {}


def _citation_url(item: dict[str, Any]) -> str:
    cites = item.get("citations") or []
    if isinstance(cites, list) and cites and isinstance(cites[0], dict):
        return str(cites[0].get("source_url") or "")
    return str(item.get("source_url") or "")


def needs_verification_mark(item: dict[str, Any]) -> bool:
    if bool(item.get("requires_verification")):
        return True
    conf = float(item.get("confidence", 1.0) or 1.0)
    pol = _load_policy().get("verification") or {}
    try:
        thr = float(pol.get("low_confidence_threshold", 0.5))
    except (TypeError, ValueError):
        thr = 0.5
    if conf < thr:
        return True
    thesis = str(item.get("thesis") or "").lower()
    url = _citation_url(item).lower()
    for pat in (_load_policy().get("propaganda_markers") or {}).get("thesis_patterns") or []:
        if re.search(str(pat), thesis, re.I):
            return True
    for pat in (_load_policy().get("propaganda_markers") or {}).get("source_url_patterns") or []:
        if re.search(str(pat), url, re.I):
            return True
    if "t.me/" in url and is_multi_source_thesis(str(item.get("thesis") or "")):
        return True
    return False


def is_multi_source_thesis(thesis: str) -> bool:
    from digest_content_quality import is_multi_topic_thesis  # noqa: WPS433

    return is_multi_topic_thesis(thesis)


def mark_in_body_enabled() -> bool:
    pol = _load_policy().get("verification") or {}
    raw = pol.get("mark_in_body", False)
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def mark_thesis_for_publication(thesis: str, item: dict[str, Any]) -> str:
    if not mark_in_body_enabled():
        return thesis
    if not needs_verification_mark(item):
        return thesis
    pol = _load_policy().get("verification") or {}
    prefix = str(pol.get("mark_prefix_ru") or "Требует верификации. ").strip()
    if not prefix:
        return thesis
    if prefix.lower() in (thesis or "").lower()[:120]:
        return thesis
    sep = "" if prefix.endswith((" ", ".", ";")) else " "
    return f"{prefix}{sep}{thesis}"


def annotate_verification_meta(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Preserve requires_verification in metadata without altering thesis for publication."""
    out: list[dict[str, Any]] = []
    for ev in events:
        row = dict(ev)
        flagged = needs_verification_mark(row)
        row["needs_verification_mark"] = flagged
        if flagged and not row.get("requires_verification"):
            row["requires_verification"] = True
        out.append(row)
    return out


def apply_marks_to_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Legacy: mutates thesis when mark_in_body is enabled; prefer annotate_verification_meta."""
    if not mark_in_body_enabled():
        return annotate_verification_meta(events)
    out: list[dict[str, Any]] = []
    for ev in events:
        row = dict(ev)
        th = str(row.get("thesis") or "")
        row["thesis"] = mark_thesis_for_publication(th, row)
        out.append(row)
    return out


def collect_unverified_news_ids(events: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for ev in events:
        if needs_verification_mark(ev):
            nid = str(ev.get("news_id") or ev.get("event_id") or "").strip()
            if nid:
                ids.append(nid)
    return ids
