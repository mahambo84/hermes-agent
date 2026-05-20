#!/usr/bin/env python3
"""RU lemmatization helpers for hybrid keyword prefilter (pymorphy3 optional)."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Callable

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
_MIN_TOKEN_LEN = 3
_ANALYZER = None
_ANALYZER_FAILED = False


def lemmatize_enabled() -> bool:
    raw = os.getenv("HERMES_HYBRID_LEMMATIZE_RU", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _is_cyrillic(token: str) -> bool:
    return any("\u0400" <= ch <= "\u04FF" for ch in token)


def _get_analyzer():
    global _ANALYZER, _ANALYZER_FAILED
    if _ANALYZER_FAILED:
        return None
    if _ANALYZER is not None:
        return _ANALYZER
    try:
        from pymorphy3 import MorphAnalyzer

        _ANALYZER = MorphAnalyzer()
    except Exception:  # noqa: BLE001
        _ANALYZER_FAILED = True
        return None
    return _ANALYZER


@lru_cache(maxsize=65536)
def lemma_token(token: str) -> str:
    """Return normal form for RU token; ASCII tokens pass through lowercased."""
    t = (token or "").strip().lower()
    if len(t) < _MIN_TOKEN_LEN:
        return t
    if not _is_cyrillic(t):
        return t
    morph = _get_analyzer()
    if morph is None:
        return t
    try:
        parsed = morph.parse(t)
        if parsed:
            return parsed[0].normal_form
    except Exception:  # noqa: BLE001
        pass
    return t


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) >= _MIN_TOKEN_LEN]


@lru_cache(maxsize=4096)
def text_lemma_set(text: str) -> frozenset[str]:
    return frozenset(lemma_token(t) for t in tokenize(text))


def keyword_lemma_set(keyword: str) -> frozenset[str]:
    return text_lemma_set(keyword)


def count_lemma_hits(text: str, keyword: str) -> int:
    """Count keyword lemma tokens present in text lemma set (0 or 1 per kw token)."""
    if not text or not keyword:
        return 0
    text_lemmas = text_lemma_set(text)
    if not text_lemmas:
        return 0
    kw_lemmas = keyword_lemma_set(keyword)
    if not kw_lemmas:
        return 0
    return sum(1 for kl in kw_lemmas if kl in text_lemmas)


def make_hit_counter() -> Callable[[str, str], int]:
    """Return hit counter: lemma-based when enabled, else substring count."""
    if not lemmatize_enabled() or _get_analyzer() is None:
        return lambda text, kw: (text or "").count(kw or "") if text and kw else 0
    return count_lemma_hits
