#!/usr/bin/env python3
"""Проверка, что текст сводки опубликован на русском языке."""

from __future__ import annotations

import re
from typing import Any

# * Минимальная доля кириллических букв среди всех букв в теле блока.
DEFAULT_MIN_CYRILLIC_RATIO = 0.55

# * Максимальная доля латинских слов среди всех слов (план v2: >30% → reject).
DEFAULT_MAX_LATIN_WORD_RATIO = 0.30

# * Типичные английские служебные/новостные маркеры в непереведённом RSS.
_EN_MARKERS = re.compile(
    r"\b(the|and|said|president|minister|according|military|forces|government|"
    r"announced|reported|officials|conflict|region|countries|launched|exercises|"
    r"involving|connected|significant|cooperation|outright)\b",
    re.I,
)

# * Явные непереведённые вставки в русском тексте сводки.
_FORBIDDEN_LOANWORDS = re.compile(
    r"\b(outright|USCIS|apprehended|disruptions?)\b",
    re.I,
)

# * Непереведённые EN-фрагменты вида «Russian President …».
_EN_ACTOR_FRAGMENT = re.compile(
    r"\b(?:Russian|American|British|European|Israeli|Iranian|Ukrainian|Belarusian|"
    r"Chinese|Syrian|Turkish|French|German)\s+(?:President|Minister|forces|military|"
    r"government|officials)\b",
    re.I,
)

_WORD_RE = re.compile(r"\b[\w\-]+\b", re.UNICODE)


def cyrillic_letter_ratio(text: str) -> float:
    letters = [c for c in (text or "") if c.isalpha()]
    if not letters:
        return 1.0
    cyr = sum(1 for c in letters if "\u0400" <= c <= "\u04FF" or c in "ёЁ")
    return cyr / len(letters)


def latin_word_ratio(text: str) -> float:
    words = _WORD_RE.findall(text or "")
    if not words:
        return 0.0
    latin = sum(1 for w in words if re.match(r"^[A-Za-z]", w))
    return latin / len(words)


def has_english_body_paragraph(text: str) -> bool:
    """True when a paragraph is predominantly English prose."""
    for para in re.split(r"\n\s*\n", text or ""):
        chunk = para.strip()
        if len(chunk) < 60:
            continue
        latin_words = re.findall(r"[a-zA-Z]{3,}", chunk)
        cyr_words = re.findall(r"[а-яёА-ЯЁ]{3,}", chunk)
        if len(latin_words) >= 6 and len(latin_words) > len(cyr_words) * 1.5:
            return True
        if _EN_MARKERS.search(chunk) and len(cyr_words) < 3:
            return True
        if _EN_ACTOR_FRAGMENT.search(chunk):
            return True
    return False


def has_untranslated_english_fragment(text: str) -> bool:
    """Detect RSS-style English clauses inside nominally Russian text."""
    body = text or ""
    if _EN_ACTOR_FRAGMENT.search(body):
        return True
    # * Подряд ≥4 латинских слов — типичный непереведённый абзац.
    if re.search(r"(?:\b[A-Za-z]{2,}\b[\s,;:\-—]{0,2}){4,}", body):
        latin = len(re.findall(r"\b[A-Za-z]{2,}\b", body))
        cyr = len(re.findall(r"[а-яёА-ЯЁ]{3,}", body))
        if latin >= 8 and latin >= cyr:
            return True
    return False


def is_russian_digest_text(
    text: str,
    *,
    min_cyrillic_ratio: float = DEFAULT_MIN_CYRILLIC_RATIO,
    max_latin_word_ratio: float = DEFAULT_MAX_LATIN_WORD_RATIO,
) -> bool:
    """Heuristic: digest body is Russian, not raw English from sources."""
    body = (text or "").strip()
    if not body:
        return False
    if len(body) < 30:
        return True
    if cyrillic_letter_ratio(body) < min_cyrillic_ratio:
        return False
    if latin_word_ratio(body) > max_latin_word_ratio:
        return False
    if has_english_body_paragraph(body):
        return False
    if has_untranslated_english_fragment(body):
        return False
    if _FORBIDDEN_LOANWORDS.search(body):
        return False
    return True


def is_russian_thesis(text: str) -> bool:
    """Short thesis line suitable for Russian-only fallback."""
    th = (text or "").strip()
    if len(th) < 20:
        return False
    return is_russian_digest_text(th, min_cyrillic_ratio=0.45, max_latin_word_ratio=0.35)


def language_quality_report(
    text: str,
    *,
    min_cyrillic_ratio: float = DEFAULT_MIN_CYRILLIC_RATIO,
    max_latin_word_ratio: float = DEFAULT_MAX_LATIN_WORD_RATIO,
) -> dict[str, Any]:
    body = (text or "").strip()
    ratio = cyrillic_letter_ratio(body)
    latin_ratio = latin_word_ratio(body)
    ok = is_russian_digest_text(
        body,
        min_cyrillic_ratio=min_cyrillic_ratio,
        max_latin_word_ratio=max_latin_word_ratio,
    )
    alerts: list[str] = []
    if not ok:
        if ratio < min_cyrillic_ratio:
            alerts.append(f"low_cyrillic_ratio:{ratio:.2f}")
        if latin_ratio > max_latin_word_ratio:
            alerts.append(f"high_latin_word_ratio:{latin_ratio:.2f}")
        if has_english_body_paragraph(body):
            alerts.append("english_paragraph_detected")
        if has_untranslated_english_fragment(body):
            alerts.append("untranslated_english_fragment")
    return {
        "language_ok": ok,
        "cyrillic_ratio": round(ratio, 3),
        "latin_word_ratio": round(latin_ratio, 3),
        "language_alerts": alerts,
    }


def apply_language_fields(block: dict[str, Any], text: str) -> dict[str, Any]:
    """Merge language_ok / language_alerts into a block dict."""
    rep = language_quality_report(text)
    out = dict(block)
    out.update(rep)
    return out
