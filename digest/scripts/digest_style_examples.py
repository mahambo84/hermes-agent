#!/usr/bin/env python3
"""Few-shot style examples from quality corpus (author gold + TASS style_reference)."""

from __future__ import annotations

import os
from typing import Any

_STYLE_DISCLAIMER = (
    "ПРИМЕРЫ ТОЛЬКО ДЛЯ СТИЛЯ И СТРУКТУРЫ ПОДАЧИ — не источник фактов, имён, цифр и терминов. "
    "Не копируй содержание примеров; используй только манеру изложения."
)


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _example_limit(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def _truncate_lead(text: str, *, max_chars: int = 320) -> str:
    t = " ".join((text or "").split())
    if len(t) <= max_chars:
        return t
    cut = t[: max_chars - 1].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "…"


def build_style_examples(
    region_id: str,
    theses: list[str],
    *,
    n_gold: int | None = None,
    n_tass: int | None = None,
) -> dict[str, Any]:
    """
    Retrieve hybrid few-shot examples: author gold (priority) + TASS style_reference.
    Returns formatted prompt block and metadata for diagnostics.
    """
    if not _truthy("DIGEST_BLOCKS_STYLE_EXAMPLES", "1"):
        return {"prompt_block": "", "gold_ids": [], "tass_ids": [], "enabled": False}

    from digest_quality_index import retrieve_similar  # noqa: WPS433

    gold_n = n_gold if n_gold is not None else _example_limit("DIGEST_BLOCKS_STYLE_EXAMPLES_GOLD_N", 2)
    tass_n = n_tass if n_tass is not None else _example_limit("DIGEST_BLOCKS_STYLE_EXAMPLES_TASS_N", 2)
    query = "\n".join(t.strip() for t in theses if t.strip())[:6000]
    if not query.strip():
        return {"prompt_block": "", "gold_ids": [], "tass_ids": [], "enabled": True, "reason": "empty_query"}

    gold_entries = retrieve_similar(
        query,
        region_id=region_id,
        quality="gold",
        top_k=gold_n,
        for_examples=True,
    )
    tass_entries = retrieve_similar(
        query,
        region_id=region_id,
        quality="style_reference",
        top_k=tass_n,
        for_examples=True,
    )

    sections: list[str] = [_STYLE_DISCLAIMER]
    gold_ids: list[str] = []
    tass_ids: list[str] = []

    if gold_entries:
        sections.append("Эталоны автора (приоритет — жанр сводки):")
        for idx, entry in enumerate(gold_entries, 1):
            eid = str(entry.get("id") or f"gold_{idx}")
            gold_ids.append(eid)
            lead = _truncate_lead(str(entry.get("text") or ""))
            sections.append(f"{idx}. [{eid}] {lead}")

    if tass_entries:
        sections.append("Примеры подачи ТАСС (дополнительный тон и лаконичность):")
        for idx, entry in enumerate(tass_entries, 1):
            eid = str(entry.get("id") or f"tass_{idx}")
            tass_ids.append(eid)
            lead = _truncate_lead(str(entry.get("text") or ""))
            sections.append(f"{idx}. [{eid}] {lead}")

    if len(sections) <= 1:
        return {
            "prompt_block": "",
            "gold_ids": gold_ids,
            "tass_ids": tass_ids,
            "enabled": True,
            "reason": "no_matches",
        }

    return {
        "prompt_block": "\n".join(sections),
        "gold_ids": gold_ids,
        "tass_ids": tass_ids,
        "enabled": True,
    }


def format_style_examples_for_prompt(region_id: str, theses: list[str]) -> str:
    """Return prompt-ready style examples block (may be empty)."""
    meta = build_style_examples(region_id, theses)
    return str(meta.get("prompt_block") or "")
