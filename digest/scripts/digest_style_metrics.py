#!/usr/bin/env python3
"""Deterministic style metrics from content_modes (sentence length, attribution)."""

from __future__ import annotations

import re
from typing import Any

_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def _word_count(sentence: str) -> int:
    return len(re.findall(r"[а-яёa-z0-9]+", sentence.lower()))


def analyze_text(
    text: str,
    *,
    mode: str = "media_analytics",
    attribution_markers: list[str] | None = None,
    min_words: int = 15,
    max_words: int = 35,
) -> dict[str, Any]:
    sentences = [s.strip() for s in _SENT_SPLIT.split(text or "") if s.strip()]
    if not sentences:
        return {"mode": mode, "sentence_count": 0, "warnings": ["empty_text"]}
    lengths = [_word_count(s) for s in sentences]
    over = sum(1 for n in lengths if n > max_words)
    under = sum(1 for n in lengths if n < min_words)
    markers = attribution_markers or [
        "по данным",
        "согласно",
        "заявил",
        "сообщил",
        "передает",
        "по сведениям",
    ]
    attr_hits = sum(
        1 for s in sentences if any(m.lower() in s.lower() for m in markers)
    )
    warnings: list[str] = []
    if sentences and over / len(sentences) > 0.15:
        warnings.append(f"too_many_long_sentences:{over}/{len(sentences)}")
    if len(text) > 400 and attr_hits == 0 and mode == "media_analytics":
        warnings.append("no_attribution_markers")
    return {
        "mode": mode,
        "sentence_count": len(sentences),
        "avg_words": round(sum(lengths) / len(lengths), 1),
        "over_max": over,
        "under_min": under,
        "attribution_sentence_ratio": round(attr_hits / len(sentences), 2),
        "warnings": warnings,
    }


def analyze_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        from digest_rules_registry import content_modes  # noqa: WPS433

        modes = content_modes()
        ma = modes.get("media_analytics") or {}
        min_w, max_w = 20, 35
        raw = str(ma.get("sentence_length_words") or "20–35")
        nums = [int(x) for x in re.findall(r"\d+", raw)]
        if len(nums) >= 2:
            min_w, max_w = nums[0], nums[1]
        markers = list(ma.get("attribution_markers") or [])
    except ImportError:
        min_w, max_w, markers = 20, 35, []

    per_block: dict[str, Any] = {}
    all_warnings: list[str] = []
    for block in payload.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "")
        text = str(block.get("digest_text") or "")
        rep = analyze_text(
            text,
            mode="media_analytics",
            attribution_markers=markers,
            min_words=min_w,
            max_words=max_w,
        )
        per_block[rid] = rep
        for w in rep.get("warnings") or []:
            all_warnings.append(f"{rid}:{w}")
    return {"per_block": per_block, "warnings": all_warnings}
