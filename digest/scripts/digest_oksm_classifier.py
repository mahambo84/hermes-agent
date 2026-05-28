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
            r"федоров\w*",
            r"реформ\w*\s+служб\w*\s+.{0,20}\s+всу",
            r"министр\w*\s+оборон\w*\s+украин",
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
            r"250\s*доллар",
            r"купюр\w*\s+номиналом\s+250",
            r"путин\w*\s+.{0,40}\s+си\b",
            r"\bси\s+.{0,40}\s+трамп",
            r"putin\s+and\s+xi",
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

# * Регионы, которым разрешён отдельный блок при одном событии (не сливать в other_world).
SINGLE_EVENT_MACRO_REGIONS: frozenset[RegionId] = frozenset(
    {
        "europe",
        "cis",
        "asia",
        "africa",
        "usa_nato",
        "russia_internal",
        "north_america",
        "latin_america",
        "oceania",
    }
)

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


_WEAK_RU_COUNTRY_ALIASES = frozenset({"российск", "россия", "рф", "росс"})


def rank_country_codes(text: str) -> list[tuple[str, int]]:
    """Rank OKSM country codes by prominence in text (subject beats incidental mention)."""
    low = (text or "").lower()
    head = low[:140]
    scored: dict[str, int] = {}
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
            if not re.search(rf"\b{re.escape(nm)}", low):
                continue
            score = 2
            if re.search(rf"\b{re.escape(nm)}", head):
                score += 2
            if code == "643" and nm in _WEAK_RU_COUNTRY_ALIASES:
                score = 1
            if re.search(
                rf"(?:министр|президент|правительств\w+|власт\w+|глава)\s+[^.]{{0,50}}{re.escape(nm)}",
                low,
                re.I,
            ):
                score += 2
            scored[code] = max(scored.get(code, 0), score)
    return sorted(scored.items(), key=lambda t: (-t[1], t[0]))


def detect_country_codes(text: str) -> list[str]:
    return [code for code, _ in rank_country_codes(text)]


def _publication_block_for_country_code(code: str) -> RegionId | None:
    mapped = _COUNTRY_PUBLICATION_BLOCK.get(code)
    if mapped:
        return mapped
    for row in load_registry().get("countries") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("code")) != code:
            continue
        macro = str(row.get("macro") or "")
        if macro == "middle_east_macro":
            return "middle_east"
        if macro in MACRO_BLOCK_LABELS:
            return macro
    return None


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
    "268": "europe",
    "756": "europe",
    "729": "africa",
    "710": "africa",
    "800": "africa",
    "180": "africa",
}


def classify_publication_block(item: dict[str, Any]) -> RegionId:
    text = _blob(item)
    if not text.strip():
        return OTHER_WORLD_ID
    ranked = rank_country_codes(text)
    strong_country: RegionId | None = None
    if ranked:
        top_score = ranked[0][1]
        top_codes = [code for code, sc in ranked if sc == top_score]
        if len(top_codes) == 1 and top_score >= 3:
            strong_country = _publication_block_for_country_code(top_codes[0])
        elif len(top_codes) == 1 and top_score >= 2:
            second_score = ranked[1][1] if len(ranked) > 1 else 0
            if top_score > second_score:
                strong_country = _publication_block_for_country_code(top_codes[0])
    overlays = _overlay_score(text)
    if overlays:
        best_overlay = max(
            overlays.items(),
            key=lambda t: (t[1], OVERLAY_BLOCKS.get(t[0], {}).get("priority", 0)),
        )
        if best_overlay[1] > 0 and not strong_country:
            return best_overlay[0]
    if strong_country:
        return strong_country
    if overlays:
        best_overlay = max(
            overlays.items(),
            key=lambda t: (t[1], OVERLAY_BLOCKS.get(t[0], {}).get("priority", 0)),
        )
        if best_overlay[1] > 0:
            return best_overlay[0]
    for code, _ in ranked:
        mapped = _publication_block_for_country_code(code)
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
    raw_single = os.environ.get(
        "DIGEST_OKSM_SINGLE_EVENT_REGIONS",
        ",".join(sorted(SINGLE_EVENT_MACRO_REGIONS)),
    )
    single_event_regions = frozenset(x.strip() for x in raw_single.split(",") if x.strip())

    order = region_block_order()
    pools: dict[RegionId, list[dict[str, Any]]] = {rid: list(groups.get(rid) or []) for rid in order}
    singles: list[dict[str, Any]] = []
    assemble_ids: list[RegionId] = []

    for rid in order:
        if rid == OTHER_WORLD_ID:
            continue
        evs = pools.get(rid) or []
        min_for_rid = 1 if rid in single_event_regions else min_own
        if len(evs) >= min_for_rid:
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
