#!/usr/bin/env python3
"""v10 assessment post-processing: content_mode, lexicon polish, forbid prose flags."""

from __future__ import annotations

import os
from typing import Any

_STYLE_TO_MODE = {
    "official_statement": "official_statements",
    "media_analytic": "media_analytics",
    "media_analytics": "media_analytics",
    "official_statements": "official_statements",
    "digest_brief": "digest_brief",
}


def resolve_content_mode(item: dict[str, Any]) -> str:
    """Map assessment item to content_modes key (media_analytics, official_statements, …)."""
    explicit = str(item.get("content_mode") or "").strip()
    if explicit in _STYLE_TO_MODE.values():
        return explicit

    pol = {}
    try:
        from digest_rules_registry import llm_authoring_policy  # noqa: WPS433

        pol = llm_authoring_policy()
    except ImportError:
        pass

    src_map = pol.get("source_type_to_mode") or {}
    if isinstance(src_map, dict):
        for key in ("source_type", "feed_type", "channel"):
            st = str(item.get(key) or "").strip().lower()
            if st and st in src_map:
                mode = str(src_map[st]).strip()
                if mode:
                    return mode

    style = str(item.get("style_profile") or "").strip().lower()
    if style in _STYLE_TO_MODE:
        return _STYLE_TO_MODE[style]

    title = str(item.get("title") or "")
    for cit in item.get("citations") or []:
        if isinstance(cit, dict) and cit.get("title"):
            title = f"{title} {cit.get('title')}"
            break
    try:
        from collect_sources import select_style_profile  # noqa: WPS433

        inferred = select_style_profile(title)
        return _STYLE_TO_MODE.get(inferred, "media_analytics")
    except ImportError:
        return "media_analytics"


def load_assessment_hints(mode: str) -> str:
    try:
        from digest_rules_registry import assessment_hints_path  # noqa: WPS433

        path = assessment_hints_path(mode)
        if path and path.is_file():
            return path.read_text(encoding="utf-8").strip()
    except ImportError:
        pass
    return ""


def build_assessment_llm_prompt(*, batch_items: list[dict[str, Any]] | None = None) -> str:
    """Assemble LLM prompt with digest_brief + dominant content_mode hints."""
    brief = load_assessment_hints("digest_brief")
    mode = "media_analytics"
    if batch_items:
        modes: dict[str, int] = {}
        for it in batch_items:
            m = resolve_content_mode(it if isinstance(it, dict) else {})
            modes[m] = modes.get(m, 0) + 1
        if modes:
            mode = max(modes, key=modes.get)  # type: ignore[arg-type]
    mode_hint = load_assessment_hints(mode)
    parts = [
        "Ты — аналитик военно-политических новостей. Для каждой новости из батча "
        'верни JSON: {"id":..., "thesis":..., "significance_1_10": 1-10, '
        '"rationale": "...", "content_mode": "media_analytics|official_statements"}. '
        "Значимость — по влиянию на конфликты (Ukraine/MiddleEast/US-Israel-Iran/Russia/NATO/Europe). "
        "Только факты из батча; thesis на русском; без @username.",
    ]
    if brief:
        parts.append("\n--- Общие требования ---\n" + brief[:4000])
    if mode_hint:
        parts.append(f"\n--- Режим: {mode} ---\n" + mode_hint[:4000])
    parts.append("\nБАТЧ:\n{items_json}\n\nОтветь только массивом JSON без обёрток.")
    return "\n".join(parts)


def polish_assessment_item(item: dict[str, Any]) -> dict[str, Any]:
    """Apply v10 lexicon + metadata on a single assessment."""
    out = dict(item)
    thesis = str(out.get("thesis") or "").strip()
    if not thesis:
        return out

    mode = resolve_content_mode(out)
    out["content_mode"] = mode

    try:
        from digest_rules_registry import (  # noqa: WPS433
            apply_style_replace_rules,
            apply_terminology_replacements,
            composition_rules_version,
            rules_hash,
            thesis_forbidden,
        )

        thesis = apply_terminology_replacements(thesis)
        thesis = apply_style_replace_rules(thesis)
        out["rules_version"] = composition_rules_version()
        out["rules_hash"] = rules_hash()

        forbidden, forbid_id = thesis_forbidden(thesis)
        if forbidden:
            out["prose_forbid_hit"] = forbid_id or "forbid_prose"
    except ImportError:
        pass

    try:
        from digest_content_quality import apply_topic_entity_lexicon  # noqa: WPS433

        thesis = apply_topic_entity_lexicon(thesis)
    except ImportError:
        try:
            from digest_content_quality import _apply_syria_entity_lexicon  # noqa: WPS433

            thesis = _apply_syria_entity_lexicon(thesis)
        except ImportError:
            pass

    out["thesis"] = thesis
    return out


def polish_assessments_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Polish all news_assessments and attach rules_applied summary."""
    out = dict(payload)
    items = out.get("news_assessments")
    if not isinstance(items, list):
        return out

    polished: list[dict[str, Any]] = []
    forbid_hits = 0
    for raw in items:
        if not isinstance(raw, dict):
            continue
        item = polish_assessment_item(raw)
        if item.get("prose_forbid_hit"):
            forbid_hits += 1
        polished.append(item)

    out["news_assessments"] = polished
    try:
        from digest_rules_registry import composition_rules_version, rules_hash  # noqa: WPS433

        out["rules_applied"] = {
            "version": composition_rules_version(),
            "hash": rules_hash(),
            "thesis_polished_count": len(polished),
            "forbid_hit_count": forbid_hits,
        }
    except ImportError:
        out["rules_applied"] = {"thesis_polished_count": len(polished), "forbid_hit_count": forbid_hits}
    return out


def filter_forbidden_assessments(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Drop items with prose_forbid_hit when DIGEST_FORBID_PROSE_DROP=1."""
    if os.environ.get("DIGEST_FORBID_PROSE_DROP", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return items, 0
    kept: list[dict[str, Any]] = []
    dropped = 0
    for it in items:
        if isinstance(it, dict) and it.get("prose_forbid_hit"):
            dropped += 1
            continue
        kept.append(it)
    return kept, dropped
