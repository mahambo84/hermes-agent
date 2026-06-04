#!/usr/bin/env python3
"""Deterministic prose linter for digest blocks (grammar hints, untranslated text, metadata)."""

from __future__ import annotations

import re
from typing import Any

# * Known untranslated English fragments from production incidents (29.05.2026).
_LATIN_PHRASE_PATTERNS: list[tuple[str, str]] = [
    (r"\bmemorandum of understanding\b", "latin_phrase:mou"),
    (r"\bMoU\b", "latin_phrase:mou_abbr"),
    (r"\bunarmed\b", "latin_phrase:unarmed"),
    (r"\bUK Charg[eé] d['']Affaires\b", "latin_phrase:uk_charge"),
    (r"\bCharg[eé] d['']Affaires\b", "latin_phrase:charge_affaires"),
    (r"\bPrimeiro Comando da Capital\b", "latin_phrase:pcc"),
    (r"\bComando Vermelho\b", "latin_phrase:cv"),
    (r"\bModern Warfare\b", "latin_phrase:game"),
    (r"\bCarnival Corporation\b", "latin_phrase:carnival"),
    (r"\bShinyHunters\b", "latin_phrase:shinyhunters"),
    (r"\bGreat Sea Interconnector\b", "latin_phrase:gsi"),
    (r"\bFinancial Times\b", "latin_phrase:ft"),
]

_SELF_PROMO_PATTERNS: list[tuple[str, str]] = [
    (r"Telegram-канал\s*[«\"].*?[»\"].*?публикует новости", "self_promo:channel"),
    (r"канал предоставляет сводную информацию", "self_promo:channel_info"),
    (r"TumanMir|Tuman\s*Mir|Туман\s*Мира", "self_promo:tuman"),
]

_SITE_CHROME_PATTERNS: list[tuple[str, str]] = [
    (r"Search\s+Menu\s+mobile", "site_chrome:rt_nav"),
    (r"Канал\s+RT\s+на\s+Telegram", "site_chrome:rt_tg"),
    (r"Новости\s+smi2\.ru", "site_chrome:smi2"),
    (r"Сгенерировано\s+с\s+помощью\s+ИИ", "site_chrome:rt_ai_watermark"),
    (r"&laquo;|&mdash;|&#\d+;", "site_chrome:html_entities"),
    (r"@rybar_africa|💸\s*Поддержать\s+нас", "site_chrome:tg_promo"),
]

_RAW_METADATA_PATTERNS: list[tuple[str, str]] = [
    (r"\bstatus\s+id\s+\d{10,}\b", "raw_metadata:status_id"),
    (r"\bномер\s+статуса\s+\d{10,}\b", "raw_metadata:status_id_ru"),
    (r"\b2060\d{13,}\b", "raw_metadata:x_post_id"),
    (r"\bAfrica CDC\b.*?\b2060\d+", "raw_metadata:africa_cdc_id"),
    (r"Также в сообщении\s*:", "meta_phrase:also_in_message"),
]

_DELEGATE_FAILURE_PATTERNS: list[tuple[str, str]] = [
    (r"отсутствуют факты", "delegate_failure:missing_facts"),
    (r"исходный материал", "delegate_failure:need_source_material"),
    (r"формирования вывода", "delegate_failure:need_source_material"),
    (r"требуется предоставить исходный", "delegate_failure:need_source_material"),
]

_CROSS_REGION_PATTERNS: list[tuple[str, str, str]] = [
    (
        "middle_east",
        r"китай|япон|тайван|кндр|северокоре|пекин|тайбэй|восточноазиат|стартов\w+\s+площад",
        "cross_region:asia_in_middle_east",
    ),
    (
        "africa",
        r"событиями в украине|деятельность на ближн\w+\s+восток",
        "cross_region:foreign_in_africa",
    ),
]

_BROKEN_INITIAL_RE = re.compile(r"\b[А-ЯЁ]\.\s*заявил", re.I)
_LOWERCASE_TITLE_START_RE = re.compile(r"(?:^|\n\n)президент\s", re.I)
_ORPHAN_FRAGMENT_RE = re.compile(r"Единая цель\s*—\s*даже после", re.I)

_GARBAGE_THESIS_RE = re.compile(
    r"^(?:[А-Яа-яЁё\s]{0,20})?\d{1,2}\.\d{2}\.\d{4}(?:\s+\d{1,2}\.\d{2})?(?:\s*\(мск\))?$",
    re.I,
)
_GARBAGE_THESIS_SHORT_RE = re.compile(
    r"^(?:украина|россия|европа|азия|африка)\s+\d{1,2}\.\d{2}\.\d{4}",
    re.I,
)

# * Gender agreement heuristics (male title + female verb).
_GENDER_MISMATCH_RE = re.compile(
    r"(?:посол|министр|премьер|генерал|глава|представитель)\s+[^.\n]{0,80}?"
    r"(?:прокомментировала|заявила|отметила|подтвердила|сказала)",
    re.I,
)

_MALE_TITLE_FEMALE_VERB_RE = re.compile(
    r"(?:К\.?\s*Хирокава|Хирокава)[^.\n]{0,40}прокомментировала",
    re.I,
)


def _latin_ratio(text: str) -> float:
    words = re.findall(r"\b[\w\-]+\b", text or "")
    if not words:
        return 0.0
    latin = sum(1 for w in words if re.match(r"^[A-Za-z]", w))
    return latin / len(words)


def lint_text(text: str, *, region_id: str = "") -> list[str]:
    """Return list of lint alert codes for a single text blob."""
    alerts: list[str] = []
    blob = text or ""
    low = blob.lower()

    ratio = _latin_ratio(blob)
    try:
        import os

        max_ratio = float(os.environ.get("DIGEST_LINT_MAX_LATIN_RATIO", "0.08"))
    except ValueError:
        max_ratio = 0.08
    if ratio > max_ratio:
        alerts.append(f"high_latin_ratio:{region_id}:{ratio:.3f}")

    for pat, code in _LATIN_PHRASE_PATTERNS:
        if re.search(pat, blob, re.I):
            alerts.append(f"{code}:{region_id}")

    for pat, code in _SELF_PROMO_PATTERNS:
        if re.search(pat, blob, re.I):
            alerts.append(f"{code}:{region_id}")

    for pat, code in _SITE_CHROME_PATTERNS:
        if re.search(pat, blob, re.I):
            alerts.append(f"{code}:{region_id}")

    for pat, code in _RAW_METADATA_PATTERNS:
        if re.search(pat, blob, re.I):
            alerts.append(f"{code}:{region_id}")

    for pat, code in _DELEGATE_FAILURE_PATTERNS:
        if re.search(pat, low, re.I):
            alerts.append(f"{code}:{region_id}")

    for rid, pat, code in _CROSS_REGION_PATTERNS:
        if region_id == rid and re.search(pat, low, re.I):
            alerts.append(f"{code}:{region_id}")

    stripped = blob.strip()
    if _GARBAGE_THESIS_RE.match(stripped) or _GARBAGE_THESIS_SHORT_RE.match(stripped):
        alerts.append(f"garbage_thesis:{region_id}")

    if _GENDER_MISMATCH_RE.search(blob) or _MALE_TITLE_FEMALE_VERB_RE.search(blob):
        alerts.append(f"gender_mismatch:{region_id}")

    if _BROKEN_INITIAL_RE.search(blob):
        alerts.append(f"broken_name_initial:{region_id}")

    if _LOWERCASE_TITLE_START_RE.search(blob):
        alerts.append(f"lowercase_title:{region_id}")

    if _ORPHAN_FRAGMENT_RE.search(blob):
        alerts.append(f"orphan_fragment:{region_id}")

    if re.search(r"\bWCA\b|\bRSF\b|\bAfrica CDC\b", blob) and not re.search(
        r"африканск|судан|ополчен|центр.*контрол.*заболев",
        low,
    ):
        alerts.append(f"untranslated_acronym:{region_id}")

    return alerts


def lint_block(block: dict[str, Any]) -> list[str]:
    rid = str(block.get("id") or "")
    text = str(block.get("digest_text") or "")
    return lint_text(text, region_id=rid)


def lint_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Analyze full blocks artifact; return summary for diagnostics."""
    all_alerts: list[str] = []
    per_block: dict[str, list[str]] = {}

    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        intro_alerts = lint_text(str(intro.get("digest_text") or ""), region_id="intro")
        if intro_alerts:
            per_block["intro"] = intro_alerts
            all_alerts.extend(intro_alerts)

    for block in payload.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "unknown")
        block_alerts = lint_block(block)
        if block_alerts:
            per_block[rid] = block_alerts
            all_alerts.extend(block_alerts)

    rf = payload.get("rf_conclusion")
    if isinstance(rf, dict):
        rf_alerts = lint_text(str(rf.get("digest_text") or ""), region_id="rf_conclusion")
        if rf_alerts:
            per_block["rf_conclusion"] = rf_alerts
            all_alerts.extend(rf_alerts)

    return {
        "alert_count": len(all_alerts),
        "alerts": all_alerts[:50],
        "per_block": per_block,
        "blocks_with_issues": len(per_block),
    }
