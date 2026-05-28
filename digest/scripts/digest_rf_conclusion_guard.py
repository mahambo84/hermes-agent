#!/usr/bin/env python3
"""Semantic validation for RF conclusion block."""

from __future__ import annotations

import re
from typing import Any

_NUMBERED_LIST_LINE = re.compile(r"^\s*\d+[\.\)]\s+", re.M)

_INVERSION_RULES: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (
        re.compile(r"газпром.*(?:ответствен|арбитраж|не выполн)", re.I),
        re.compile(r"(?:в пользу|правовая позиция в пользу).*(?:российск|рф|росси)", re.I),
    ),
    (
        re.compile(r"(?:удар|поражени|атак).*(?:всу|украин)", re.I),
        re.compile(r"(?:в пользу|выгод).*(?:российск|рф|москв)", re.I),
    ),
)


def _mostly_numbered_list(text: str) -> bool:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 4:
        return False
    numbered = sum(1 for ln in lines if _NUMBERED_LIST_LINE.match(ln))
    return numbered >= len(lines) * 0.6


def has_semantic_inversion(text: str) -> bool:
    blob = text or ""
    for harm_pat, benefit_pat in _INVERSION_RULES:
        if harm_pat.search(blob) and benefit_pat.search(blob):
            return True
    return False


def validate_rf_conclusion(
    text: str,
    block_summaries: list[dict[str, Any]] | None = None,
) -> tuple[bool, str, list[str]]:
    """
    Return (ok, text_or_empty, alerts).
    On failure returns empty text — do not publish harmful conclusion.
    """
    _ = block_summaries
    alerts: list[str] = []
    body = (text or "").strip()
    if not body:
        return True, "", alerts
    if _mostly_numbered_list(body) and len(body) < 1200:
        alerts.append("rf_conclusion_numbered_list_only")
        return False, "", alerts
    if has_semantic_inversion(body):
        alerts.append("rf_conclusion_semantic_inversion")
        return False, "", alerts
    low = body.lower()
    if "сохраняется повышенная турбулентность" in low:
        alerts.append("rf_conclusion_template_like")
        return False, "", alerts
    if low.count("по направлению «") >= 2 and "мониторинг первичных источников" in low:
        alerts.append("rf_conclusion_template_like")
        return False, "", alerts
    if "для москвы приоритетны раннее выявление эскалации" in low and len(body) < 500:
        alerts.append("rf_conclusion_template_like")
        return False, "", alerts
    try:
        from digest_content_quality import is_legacy_rf_conclusion_template  # noqa: WPS433

        if is_legacy_rf_conclusion_template(body):
            alerts.append("rf_conclusion_template_like")
            return False, "", alerts
    except ImportError:
        pass
    return True, body, alerts
