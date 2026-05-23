#!/usr/bin/env python3
"""ОКСМ-классификация событий и идентификаторы блоков публикации."""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

RegionId = str

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "oksm_registry.json"

OVERLAY_BLOCKS: dict[RegionId, dict[str, Any]] = {
    "ukraine_line": {
        "label": "Украина",
        "priority": 100,
        "patterns": (
            r"\bукраин",
            r"\bвсу\b",
            r"\bзеленск",
            r"\bкиев",
            r"\bдонбасс",
            r"\bстаробель",
            r"\bстаробиль",
            r"\bрубикон",
            r"\bсибига",
            r"\bтихановск",
            r"\bukraine\b",
        ),
    },
    "middle_east": {
        "label": "Ближний Восток",
        "priority": 90,
        "patterns": (
            r"\bгаз[аы]",
            r"\bизраил",
            r"\bпалестин",
            r"\bиран",
            r"\bтегеран",
            r"\bсирия",
            r"\bсири",
            r"\bливан",
            r"\bхезболл",
            r"\bхамас",
            r"\bхадж",
            r"\bдняо\b",
            r"\bgaza\b",
            r"\bisrael\b",
            r"\biran\b",
        ),
    },
    "usa_nato": {
        "label": "США и НАТО",
        "priority": 85,
        "patterns": (
            r"\bсша\b",
            r"\bнато\b",
            r"\buscis\b",
            r"\bгрин-карт",
            r"\bтрамп\w*",
            r"\bфедеральн\w+\s+резерв",
            r"\bspacex\b",
            r"\bstarship\b",
            r"\bnato\b",
            r"\busa\b",
        ),
    },
    "russia_internal": {
        "label": "Россия",
        "priority": 80,
        "patterns": (
            r"\bсобянин",
            r"\bмоскв",
            r"\bнебензя",
            r"\bкремл",
            r"\bвс\s*рф\b",
        ),
    },
}

MACRO_BLOCK_LABELS: dict[RegionId, str] = {
    "europe": "Европа",
    "cis": "СНГ",
    "asia": "Азия",
    "africa": "Африка",
    "north_america": "Северная Америка",
    "latin_america": "Латинская Америка",
    "oceania": "Океания",
    "middle_east_macro": "Ближний Восток",
}

OTHER_WORLD_ID: RegionId = "other_world"
OTHER_WORLD_LABEL = "Другие регионы мира"

DEFAULT_BLOCK_ORDER: tuple[RegionId, ...] = (
    "ukraine_line",
    "middle_east",
    "usa_nato",
    "russia_internal",
    "europe",
    "cis",
    "asia",
    "africa",
    "north_america",
    "latin_america",
    "oceania",
    "other_world",
)


@lru_cache(maxsize=1)
def load_registry() -> dict[str, Any]:
    if not DATA_FILE.is_file():
        return {"countries": [], "macro_regions": {}}
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def region_block_order() -> list[RegionId]:
    raw = os.environ.get(
        "DIGEST_REGION_BLOCK_ORDER",
        os.environ.get("DIGEST_REGION_BLOCKS", ",".join(DEFAULT_BLOCK_ORDER)),
    )
    return [x.strip() for x in raw.split(",") if x.strip()]


def region_labels() -> dict[RegionId, str]:
    labels = dict(MACRO_BLOCK_LABELS)
    for rid, meta in OVERLAY_BLOCKS.items():
        labels[rid] = str(meta.get("label") or rid)
    labels[OTHER_WORLD_ID] = OTHER_WORLD_LABEL
    return labels


def _blob(item: dict[str, Any]) -> str:
    return " ".join(
        [
            str(item.get("thesis") or ""),
            str(item.get("title") or ""),
            " ".join(str(t) for t in (item.get("region_tags") or [])),
        ]
    ).lower()


def detect_country_codes(text: str) -> list[str]:
    low = (text or "").lower()
    found: list[str] = []
    for row in load_registry().get("countries") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        names = [str(row.get("name_ru") or "").lower()]
        names.extend(str(a).lower() for a in (row.get("aliases") or []))
        for nm in names:
            if len(nm) < 4:
                continue
            if re.search(rf"\b{re.escape(nm)}", low):
                found.append(code)
                break
    return found


def primary_macro_region(item: dict[str, Any]) -> RegionId:
    codes = detect_country_codes(_blob(item))
    if not codes:
        return OTHER_WORLD_ID
    macro_counts: dict[str, int] = {}
    for row in load_registry().get("countries") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("code")) in codes:
            macro = str(row.get("macro") or OTHER_WORLD_ID)
            macro_counts[macro] = macro_counts.get(macro, 0) + 1
    if not macro_counts:
        return OTHER_WORLD_ID
    return max(macro_counts.items(), key=lambda t: t[1])[0]


def _overlay_score(text: str) -> dict[RegionId, int]:
    scores: dict[RegionId, int] = {}
    for rid, meta in OVERLAY_BLOCKS.items():
        for pat in meta.get("patterns") or ():
            if re.search(str(pat), text, re.I):
                scores[rid] = scores.get(rid, 0) + 1
                break
    if re.search(r"совет\s*безопасности|небензя|старобель|старобиль", text, re.I):
        scores["ukraine_line"] = scores.get("ukraine_line", 0) + 2
    return scores


_COUNTRY_PUBLICATION_BLOCK: dict[str, RegionId] = {
    "804": "ukraine_line",
    "643": "russia_internal",
    "840": "usa_nato",
    "112": "cis",
    "498": "europe",
}


def classify_publication_block(item: dict[str, Any]) -> RegionId:
    text = _blob(item)
    if not text.strip():
        return OTHER_WORLD_ID
    overlays = _overlay_score(text)
    if overlays:
        best = max(
            overlays.items(),
            key=lambda t: (t[1], OVERLAY_BLOCKS.get(t[0], {}).get("priority", 0)),
        )
        if best[1] > 0:
            return best[0]
    codes = detect_country_codes(text)
    for code in codes:
        mapped = _COUNTRY_PUBLICATION_BLOCK.get(code)
        if mapped:
            return mapped
    macro = primary_macro_region(item)
    if macro == "middle_east_macro":
        return "middle_east"
    if macro in MACRO_BLOCK_LABELS:
        return macro
    return OTHER_WORLD_ID


def annotate_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        row = dict(it)
        pb = classify_publication_block(row)
        row["primary_region"] = pb
        row["publication_block"] = pb
        codes = detect_country_codes(_blob(row))
        if codes:
            row["country_codes"] = codes
        tags = list(row.get("region_tags") or [])
        if pb and pb not in tags:
            tags.append(pb)
        row["region_tags"] = tags
        out.append(row)
    return out


def group_by_publication_block(
    items: list[dict[str, Any]],
    *,
    block_ids: list[RegionId] | None = None,
) -> dict[RegionId, list[dict[str, Any]]]:
    ids = block_ids or region_block_order()
    annotated = annotate_items(items)
    groups: dict[RegionId, list[dict[str, Any]]] = {rid: [] for rid in ids}
    overflow: list[dict[str, Any]] = []
    for it in annotated:
        pb = str(it.get("publication_block") or OTHER_WORLD_ID)
        if pb in groups:
            groups[pb].append(it)
        else:
            overflow.append(it)
    if overflow:
        groups.setdefault(OTHER_WORLD_ID, []).extend(overflow)
    for rid in ids:
        groups[rid].sort(
            key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
        )
    return groups


def publication_assembly_plan(
    groups: dict[RegionId, list[dict[str, Any]]],
    *,
    min_events_own_message: int = 2,
) -> tuple[list[RegionId], dict[RegionId, list[dict[str, Any]]]]:
    try:
        min_own = int(os.environ.get("DIGEST_OKSM_MIN_EVENTS_OWN_MESSAGE", str(min_events_own_message)))
    except ValueError:
        min_own = min_events_own_message

    order = region_block_order()
    pools: dict[RegionId, list[dict[str, Any]]] = {rid: list(groups.get(rid) or []) for rid in order}
    singles: list[dict[str, Any]] = []
    assemble_ids: list[RegionId] = []

    for rid in order:
        if rid == OTHER_WORLD_ID:
            continue
        evs = pools.get(rid) or []
        if len(evs) >= min_own:
            assemble_ids.append(rid)
        elif evs:
            singles.extend(evs)
            pools[rid] = []

    ow = list(pools.get(OTHER_WORLD_ID) or [])
    ow.extend(singles)
    if ow:
        pools[OTHER_WORLD_ID] = ow
        if OTHER_WORLD_ID not in assemble_ids:
            assemble_ids.append(OTHER_WORLD_ID)

    return assemble_ids, pools
