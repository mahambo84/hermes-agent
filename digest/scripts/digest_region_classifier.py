#!/usr/bin/env python3
"""Assign primary_region to news assessments for per-block digest assembly."""

from __future__ import annotations

import re
from typing import Any

RegionId = str

PILOT_REGION_ORDER: list[tuple[RegionId, str]] = [
    ("europe", "Европа"),
    ("ukraine", "Украина"),
    ("middle_east", "Ближний Восток"),
]

REGION_LABELS: dict[RegionId, str] = {rid: lbl for rid, lbl in PILOT_REGION_ORDER}

TAILS_BLOCK_ID: RegionId = "tails"
TAILS_BLOCK_LABEL = "Прочее и выпавшие хвосты"

REGION_PATTERNS: dict[RegionId, tuple[str, ...]] = {
    "ukraine": (
        r"\bукраин",
        r"\bукраин[аы]",
        r"\bхарьков",
        r"\bхерсон",
        r"\bзапорож",
        r"\bвсу\b",
        r"\bвс\s*рф\b",
        r"\bкиев",
        r"\bлукашенко",
        r"\bбеларус",
        r"\bприднестров",
        r"\bдонбасс",
        r"\bкрым",
        r"\bukraine\b",
        r"\bkherson\b",
        r"\bzaporizh",
    ),
    "middle_east": (
        r"\bгаз[аы]",
        r"\bизраил",
        r"\bпалестин",
        r"\bиран",
        r"\bтегеран",
        r"\bсирия",
        r"\bсири",
        r"\bйемен",
        r"\bливан",
        r"\bхезболл",
        r"\bхамас",
        r"\bормуз",
        r"\bgaza\b",
        r"\bisrael\b",
        r"\biran\b",
        r"\bsyria\b",
        r"\bhouthi",
    ),
    "europe": (
        r"\bевроп",
        r"\bевросоюз",
        r"\bнато\b",
        r"\bевропарламент",
        r"\bвеликобритан",
        r"\bбритан",
        r"\bангли",
        r"\bфранц",
        r"\bгерман",
        r"\bпольш",
        r"\bмолдов",
        r"\bчерномор",
        r"\brivet\s*joint",
        r"\bсовет\s*безопасности\s*оон",
        r"\bнидерланд",
        r"\bсловак",
        r"\bчех",
        r"\bнорвег",
        r"\bшвец",
        r"\beu\b",
        r"\bnato\b",
        r"\buk\b",
        r"\bmoldova\b",
        r"\bimf\b",
        r"\bмвф\b",
    ),
}

_OTHER_ID: RegionId = "other"


def _blob(item: dict[str, Any]) -> str:
    parts = [
        str(item.get("thesis") or ""),
        str(item.get("title") or ""),
        " ".join(str(t) for t in (item.get("region_tags") or [])),
    ]
    return " ".join(parts).lower()


def score_regions(text: str) -> dict[RegionId, int]:
    scores: dict[RegionId, int] = {rid: 0 for rid, _ in PILOT_REGION_ORDER}
    scores[_OTHER_ID] = 0
    low = (text or "").lower()
    for rid, patterns in REGION_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, low, re.I):
                scores[rid] = scores.get(rid, 0) + 1
    return scores


def classify_primary_region(item: dict[str, Any]) -> RegionId:
    """Best-effort primary region for pilot blocks."""
    text = _blob(item)
    if not text.strip():
        return _OTHER_ID
    scores = score_regions(text)
    best_pilot = max(
        ((rid, scores.get(rid, 0)) for rid, _ in PILOT_REGION_ORDER),
        key=lambda t: t[1],
    )
    if best_pilot[1] > 0:
        return best_pilot[0]
    return _OTHER_ID


def annotate_assessments(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copies with primary_region set."""
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        row = dict(it)
        row["primary_region"] = classify_primary_region(row)
        tags = list(row.get("region_tags") or [])
        pr = row["primary_region"]
        if pr and pr not in tags:
            tags.append(pr)
        row["region_tags"] = tags
        out.append(row)
    return out


def group_by_region(
    items: list[dict[str, Any]],
    *,
    region_ids: list[RegionId] | None = None,
) -> dict[RegionId, list[dict[str, Any]]]:
    """Group annotated items; default pilot trio."""
    ids = region_ids or [rid for rid, lbl in PILOT_REGION_ORDER]
    annotated = annotate_assessments(items)
    groups: dict[RegionId, list[dict[str, Any]]] = {rid: [] for rid in ids}
    groups[_OTHER_ID] = []
    for it in annotated:
        pr = str(it.get("primary_region") or _OTHER_ID)
        if pr in groups:
            groups[pr].append(it)
        else:
            groups[_OTHER_ID].append(it)
    for rid in ids:
        groups[rid].sort(
            key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
        )
    return groups
