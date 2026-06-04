#!/usr/bin/env python3
"""Early input hygiene: self-promo, raw metadata, low-relevance noise."""

from __future__ import annotations

import os
import re
from typing import Any

_SELF_PROMO_RES = [
    re.compile(r"Telegram-канал\s*[«\"].*?[»\"].*?публикует", re.I),
    re.compile(r"канал предоставляет сводную информацию", re.I),
    re.compile(r"TumanMir|Tuman\s*Mir|Туман\s*Мира", re.I),
]

_RAW_META_RES = [
    re.compile(r"\bstatus\s+id\s+\d{10,}\b", re.I),
    re.compile(r"\b2060\d{13,}\b"),
    re.compile(r"конкретные детали описания события не доступны", re.I),
]

_LOW_RELEVANCE_RES = [
    re.compile(r"Modern Warfare\s*\d", re.I),
    re.compile(r"Carnival Corporation.*утечк", re.I),
    re.compile(r"38\s+градусов.*Париж.*аудитор", re.I),
    re.compile(r"Infinity Ward", re.I),
]


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def input_hygiene_enabled() -> bool:
    return _truthy("DIGEST_INPUT_HYGIENE", "0")


def _hit_reason(text: str) -> str | None:
    blob = text or ""
    if _truthy("DIGEST_FORBID_SELF_PROMO", "1"):
        for pat in _SELF_PROMO_RES:
            if pat.search(blob):
                return "self_promo"
    if _truthy("DIGEST_FORBID_RAW_METADATA", "1"):
        for pat in _RAW_META_RES:
            if pat.search(blob):
                return "raw_metadata"
    if _truthy("DIGEST_TOPIC_CLASSIFIER", "0") or _truthy("DIGEST_INPUT_HYGIENE", "0"):
        for pat in _LOW_RELEVANCE_RES:
            if pat.search(blob):
                return "low_relevance"
    return None


def filter_assessment_item(item: dict[str, Any]) -> dict[str, Any]:
    """Annotate or mark item for drop based on hygiene rules."""
    if not input_hygiene_enabled():
        return item
    out = dict(item)
    thesis = str(out.get("thesis") or "")
    title = str(out.get("title") or "")
    blob = f"{title} {thesis}"
    reason = _hit_reason(blob)
    if reason:
        out["input_hygiene_hit"] = reason
        if _truthy("DIGEST_FORBID_PROSE_DROP", "0") or reason in ("self_promo", "raw_metadata"):
            out["prose_forbid_hit"] = out.get("prose_forbid_hit") or f"hygiene_{reason}"
    return out


def filter_assessments(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Apply hygiene to assessment list; return (items, drop_count)."""
    if not input_hygiene_enabled():
        return items, 0
    out: list[dict[str, Any]] = []
    dropped = 0
    for raw in items:
        if not isinstance(raw, dict):
            continue
        item = filter_assessment_item(raw)
        if item.get("prose_forbid_hit") and str(item.get("prose_forbid_hit", "")).startswith("hygiene_"):
            if _truthy("DIGEST_FORBID_PROSE_DROP", "1"):
                dropped += 1
                continue
        out.append(item)
    return out, dropped


def force_translate_english_fragments(text: str) -> str:
    """Deterministic replacements for common untranslated fragments."""
    if not _truthy("DIGEST_FORCE_TRANSLATE_EN", "0"):
        return text
    out = text or ""
    replacements = [
        (r"\bmemorandum of understanding\b", "меморандум о взаимопонимании"),
        (r"\bMoU\b", "меморандум о взаимопонимании"),
        (r"\bunarmed\b", "безоружных"),
        (r"\bUK Charg[eé] d['']Affaires\b", "временный поверенный в делах Великобритании"),
        (r"\bCharg[eé] d['']Affaires\b", "временный поверенный в делах"),
        (r"\bFinancial Times\b", "Financial Times"),
        (r"\bAfrica CDC\b", "Африканский центр по контролю и профилактике заболеваний"),
        (r"\bWCA\b", "Западно-Центральная Африка"),
        (r"\bRSF\b", "Силы быстрой поддержки"),
    ]
    for pat, repl in replacements:
        out = re.sub(pat, repl, out, flags=re.I)
    return out
