#!/usr/bin/env python3
"""Валидация thesis: один сюжет, split при склейке, без reject roundup."""

from __future__ import annotations

import re
from typing import Any

from digest_content_quality import (  # noqa: WPS433
    is_multi_topic_thesis,
    split_thesis_sentences,
)


def _is_telegram_roundup_url(url: str) -> bool:
    low = (url or "").lower()
    return "t.me/" in low or "telegram" in low


def validate_and_split_assessment(
    thesis: str,
    *,
    source_url: str = "",
    max_part_chars: int = 650,
) -> list[str]:
    """
    Return list of thesis parts (1+). Never empty if input had text.
    Multi-topic → split; single topic → [thesis].
    """
    text = re.sub(r"\s+", " ", (thesis or "").strip())
    if not text:
        return []
    if not is_multi_topic_thesis(text):
        return [text[:max_part_chars]]

    parts = [p.strip() for p in split_thesis_sentences(text) if len(p.strip()) >= 25]
    if len(parts) < 2:
        return [text[:max_part_chars]]

    out: list[str] = []
    for part in parts:
        chunk = part[:max_part_chars].strip()
        if len(chunk) >= 25:
            out.append(chunk)
    return out if out else [text[:max_part_chars]]


def expand_assessment_rows(
    assessment: dict[str, Any],
    *,
    event_id: str,
) -> list[dict[str, Any]]:
    """Split one final_assessment into multiple rows if thesis is multi-topic."""
    thesis = str(assessment.get("thesis") or "").strip()
    url = ""
    cites = assessment.get("citations") or []
    if isinstance(cites, list) and cites and isinstance(cites[0], dict):
        url = str(cites[0].get("source_url") or "")

    parts = validate_and_split_assessment(thesis, source_url=url)
    if len(parts) <= 1:
        row = dict(assessment)
        if parts:
            row["thesis"] = parts[0]
        if _is_telegram_roundup_url(url) and len(parts) > 1:
            row["requires_verification"] = True
        return [row]

    rows: list[dict[str, Any]] = []
    for idx, part in enumerate(parts):
        row = dict(assessment)
        row["thesis"] = part
        row["news_id"] = f"{event_id}__v{idx}" if event_id else assessment.get("news_id")
        meta = dict(row.get("pipeline_meta") or {}) if isinstance(row.get("pipeline_meta"), dict) else {}
        meta["split_from"] = event_id
        meta["split_part"] = idx
        row["pipeline_meta"] = meta
        if _is_telegram_roundup_url(url):
            row["requires_verification"] = True
        rows.append(row)
    return rows
