#!/usr/bin/env python3
"""Детерминированное качество текста: регионы, мульти-тезисы, язык, запевка, дедуп."""

from __future__ import annotations

import os
import re
from typing import Any

RegionId = str

# * Региональные маркеры для классификации абзацев и разбиения склеенных тезисов.
REGION_MARKER_PATTERNS: dict[RegionId, tuple[str, ...]] = {
    "ukraine": (
        r"\bукраин",
        r"\bвсу\b",
        r"\bвс\s*рф\b",
        r"\bзеленск",
        r"\bкиев",
        r"\bхарьков",
        r"\bлуганск",
        r"\bдонбасс",
        r"\bстаробель",
        r"\bстаробиль",
        r"\bрубикон",
        r"\bлукашенко",
        r"\bбеларус",
        r"\bсибига",
        r"\bтихановск",
        r"\bukraine\b",
    ),
    "middle_east": (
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
        r"\bмекк",
        r"\bдняо\b",
        r"\bgaza\b",
        r"\bisrael\b",
        r"\biran\b",
    ),
    "europe": (
        r"\bевроп",
        r"\bевросоюз",
        r"\bнато\b",
        r"\bвеликобритан",
        r"\bбритан",
        r"\bфранц",
        r"\bгерман",
        r"\bгамбург",
        r"\bганновер",
        r"\bмолдов",
        r"\bсловак",
        r"\bфицо",
        r"\bмерц",
        r"\bмакрон",
        r"\bнорвег",
        r"\bсикорск",
        r"\bфицо",
        r"\beu\b",
        r"\bnato\b",
        r"\bmoldova\b",
    ),
}

# * Сюжеты США / внутренняя РФ — не в пилотные блоки «Европа»/«Украина»/БВ.
_USA_MARKERS = (
    r"\bгрин-карт",
    r"\buscis\b",
    r"\bфедеральн\w+\s+резерв",
    r"\bкеvin\s+warsh\b",
    r"\bкевин\w+\s+уорш",
    r"\bтрамп\w*",
    r"\bspacex\b",
    r"\bstarship\b",
)
_RUSSIA_INTERNAL_MARKERS = (
    r"\bсобянин",
    r"\bмоскв",
    r"\bнебензя",
    r"\bкремл",
)

_MILITARY_HINTS = re.compile(
    r"\b(всу|вс\s*рф|удар|дрон|обстрел|фронт|оккуп|военн|перемири|совбез|"
    r"бпла|ракет|артиллер|наступлен|эскалац)\w*",
    re.I,
)

_PLACEHOLDER_PARA = re.compile(
    r"^(?:Событие связано с|Спецпредставитель .{0,80} опубликовал/?репостнул)",
    re.I | re.M,
)

# * Обязательная русификация частых англицизмов из первичных цитат.
_LOANWORD_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\boutright\b", re.I), "окончательно"),
    (re.compile(r"\bUSCIS\b"), "миграционной службы США"),
    (re.compile(r"\bEuronews\b", re.I), "Euronews"),
    (re.compile(r"\bShahed-136\b", re.I), "Shahed-136"),
    (re.compile(r"\bGarpiya-A1\b", re.I), "Garpiya-A1"),
)

_TIE_PRIORITY: dict[RegionId, int] = {
    "ukraine": 3,
    "middle_east": 2,
    "europe": 1,
}

_PILOT_REGIONS: tuple[RegionId, ...] = ("europe", "ukraine", "middle_east")


def _truthy(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def min_significance_for_block(mode: str | None = None) -> int:
    raw = os.environ.get("DIGEST_BLOCK_MIN_SIGNIFICANCE", "").strip()
    if raw:
        try:
            return max(1, min(10, int(raw)))
        except ValueError:
            pass
    if (mode or "").lower() == "weekly":
        return 3
    return 4


def max_events_per_block() -> int:
    raw = os.environ.get("DIGEST_BLOCK_MAX_EVENTS", "8").strip()
    try:
        return max(1, min(24, int(raw)))
    except ValueError:
        return 8


def region_hits(text: str) -> dict[RegionId, int]:
    low = (text or "").lower()
    scores: dict[RegionId, int] = {rid: 0 for rid in _PILOT_REGIONS}
    for rid, patterns in REGION_MARKER_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, low, re.I):
                scores[rid] = scores.get(rid, 0) + 1
                break
    return scores


def region_families_in_text(text: str) -> set[RegionId]:
    hits = region_hits(text)
    return {rid for rid, n in hits.items() if n > 0}


def forces_non_pilot_region(text: str) -> bool:
    low = (text or "").lower()
    for pat in _USA_MARKERS:
        if re.search(pat, low, re.I):
            return True
    for pat in _RUSSIA_INTERNAL_MARKERS:
        if re.search(pat, low, re.I):
            return True
    return False


def is_multi_topic_thesis(thesis: str) -> bool:
    """True when thesis clearly mixes two or more regional lines."""
    text = (thesis or "").strip()
    if len(text) < 50:
        return False
    families = region_families_in_text(text)
    if len(families) >= 2:
        return True
    if forces_non_pilot_region(text) and families:
        return True
    # * Несколько независимых предложений с разными гео-маркерами.
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if len(p.strip()) >= 25]
    if len(parts) < 2:
        return False
    part_families = [region_families_in_text(p) for p in parts]
    union: set[RegionId] = set()
    for fam in part_families:
        union |= fam
    if len(union) >= 2:
        return True
    if len(parts) >= 2 and forces_non_pilot_region(text):
        non_pilot_parts = sum(1 for p in parts if forces_non_pilot_region(p))
        pilot_parts = sum(1 for p in parts if region_families_in_text(p))
        return non_pilot_parts >= 1 and pilot_parts >= 1
    return False


def split_thesis_sentences(thesis: str) -> list[str]:
    text = re.sub(r"\s+", " ", (thesis or "").strip())
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if len(p.strip()) >= 30]
    if len(parts) >= 2:
        return parts
    return [text] if text else []


def explode_multi_topic_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split glued Telegram-style theses into separate assessable rows."""
    if not _truthy("DIGEST_EXPLODE_MULTI_TOPIC", "1"):
        return items
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        thesis = str(it.get("thesis") or "").strip()
        nid = str(it.get("news_id") or "").strip()
        if not is_multi_topic_thesis(thesis):
            out.append(it)
            continue
        parts = split_thesis_sentences(thesis)
        if len(parts) < 2:
            out.append(it)
            continue
        for idx, part in enumerate(parts):
            row = dict(it)
            row["thesis"] = part
            if nid:
                row["news_id"] = f"{nid}__p{idx}"
            meta = dict(row.get("pipeline_meta") or {}) if isinstance(row.get("pipeline_meta"), dict) else {}
            meta["split_from"] = nid
            meta["split_part"] = idx
            row["pipeline_meta"] = meta
            out.append(row)
    return out


def classify_primary_region_enhanced(item: dict[str, Any]) -> RegionId:
    """Delegate to OKSM publication block classifier when available."""
    try:
        from digest_oksm_classifier import classify_publication_block  # noqa: WPS433

        return classify_publication_block(item)
    except ImportError:
        pass
    parts = [
        str(item.get("thesis") or ""),
        str(item.get("title") or ""),
        " ".join(str(t) for t in (item.get("region_tags") or [])),
    ]
    text = " ".join(parts).lower()
    if not text.strip():
        return "other"
    if forces_non_pilot_region(text):
        ukr = region_hits(text).get("ukraine", 0)
        me = region_hits(text).get("middle_east", 0)
        if ukr == 0 and me == 0:
            return "other"
    scores = region_hits(text)
    if re.search(r"совет\s*безопасности|небензя|старобель|старобиль|всу\b", text, re.I):
        scores["ukraine"] = scores.get("ukraine", 0) + 2
    best_score = max(scores.get(rid, 0) for rid in _PILOT_REGIONS)
    if best_score <= 0:
        return "other"
    candidates = [(rid, scores.get(rid, 0)) for rid in _PILOT_REGIONS if scores.get(rid, 0) > 0]
    rid_best, _ = max(candidates, key=lambda t: (t[1], _TIE_PRIORITY.get(t[0], 0)))
    return rid_best


def event_eligible_for_region_block(
    item: dict[str, Any],
    region_id: RegionId,
    *,
    mode: str | None = None,
) -> bool:
    """Filter soft/low-significance items out of military-political region blocks."""
    if region_id in ("tails", "other"):
        return True
    thesis = str(item.get("thesis") or "")
    sig = int(item.get("significance_1_10", 0) or 0)
    min_sig = min_significance_for_block(mode)
    if sig >= min_sig:
        return True
    if _MILITARY_HINTS.search(thesis):
        return True
    from digest_region_classifier import classify_primary_region  # noqa: WPS433

    pr = classify_primary_region(item)
    if pr != region_id:
        return False
    return sig >= min_sig - 1 and _MILITARY_HINTS.search(thesis)


def filter_events_for_block(
    events: list[dict[str, Any]],
    region_id: RegionId,
    *,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    kept = [e for e in events if event_eligible_for_region_block(e, region_id, mode=mode)]
    kept.sort(key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))))
    return kept[: max_events_per_block()]


def normalize_publication_lexicon(text: str) -> str:
    out = text or ""
    for pat, repl in _LOANWORD_REPLACEMENTS:
        out = pat.sub(repl, out)
    out = re.sub(r"\bПакстанск", "Пакистанск", out, flags=re.I)
    return out


def strip_placeholder_paragraphs(text: str) -> str:
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        chunk = part.strip()
        if not chunk:
            continue
        if _PLACEHOLDER_PARA.match(chunk):
            continue
        if len(chunk) < 50 and "связано с" in chunk.lower() and chunk.endswith("."):
            continue
        kept.append(chunk)
    return "\n\n".join(kept).strip()


def paragraph_allowed_in_block(
    paragraph: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
) -> bool:
    if region_id in ("tails", "other"):
        return True
    if re.search(r"\b(мали|африк|сахел)\b", paragraph, re.I):
        pool_africa = any(
            re.search(r"\b(мали|африк|сахел)\b", str(e.get("thesis") or ""), re.I) for e in events
        )
        if not pool_africa:
            return False
    para_f = region_families_in_text(paragraph)
    if forces_non_pilot_region(paragraph):
        pool_usa_ru = any(forces_non_pilot_region(str(e.get("thesis") or "")) for e in events)
        if not pool_usa_ru:
            return False
    if not para_f:
        return True
    if region_id in para_f:
        return True
    pool_f: set[RegionId] = set()
    for e in events:
        pool_f |= region_families_in_text(str(e.get("thesis") or ""))
    if para_f & pool_f:
        return True
    return False


def strip_mismatched_paragraphs(
    text: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
) -> str:
    """Drop paragraphs whose dominant region conflicts with the block (generalized Mali filter)."""
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        if paragraph_allowed_in_block(part, region_id, events):
            kept.append(part)
    return "\n\n".join(kept).strip() if kept else (text or "").strip()


def polish_block_prose(
    text: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
) -> str:
    t = strip_placeholder_paragraphs(text)
    t = strip_mismatched_paragraphs(t, region_id, events)
    t = normalize_publication_lexicon(t)
    return t.strip()


def thesis_one_liner(thesis: str, *, max_len: int = 220) -> str:
    one = re.sub(r"\s+", " ", (thesis or "").strip())
    if not one:
        return ""
    first = split_thesis_sentences(one)[0] if is_multi_topic_thesis(one) else one
    first = first.strip()
    if len(first) > max_len:
        cut = first[: max_len - 1].rsplit(" ", 1)[0]
        return cut + "…"
    return first


def _intro_dedupe_key(text: str) -> str:
    lowered = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", " ", (text or "").lower())
    return " ".join(lowered.split())[:120]


def build_intro_from_assessments(
    approved: list[dict[str, Any]],
    block_summaries: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """
    Compact intro from top theses — not copy-paste of block opening paragraphs.
    """
    block_keys: set[str] = set()
    for block in block_summaries:
        for para in re.split(r"\n\s*\n", str(block.get("digest_text") or "")):
            k = _intro_dedupe_key(para)
            if k:
                block_keys.add(k)

    ranked = sorted(
        approved,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )
    by_region: dict[str, list[dict[str, Any]]] = {}
    for ev in ranked:
        pr = classify_primary_region_enhanced(ev)
        by_region.setdefault(pr, []).append(ev)
    region_pick_order = [
        "ukraine_line",
        "ukraine",
        "middle_east",
        "usa_nato",
        "russia_internal",
        "europe",
        "other_world",
        "other",
    ]
    pick_queue: list[dict[str, Any]] = []
    for pr in region_pick_order:
        pick_queue.extend(by_region.get(pr, [])[:1])
    for ev in ranked:
        if ev not in pick_queue:
            pick_queue.append(ev)

    lines: list[str] = []
    used: list[str] = []
    seen: set[str] = set()
    for ev in pick_queue:
        if len(lines) >= 3:
            break
        line = thesis_one_liner(str(ev.get("thesis") or ""))
        if len(line) < 35:
            continue
        key = _intro_dedupe_key(line)
        if not key or key in seen or key in block_keys:
            continue
        seen.add(key)
        lines.append(line)
        nid = ev.get("news_id")
        if nid:
            used.append(str(nid))
    if not lines:
        return "", []
    intro = "Основная динамика периода: " + "; ".join(lines)
    max_intro = int(os.environ.get("DIGEST_INTRO_MAX_CHARS", "2500"))
    return intro[:max_intro], used[:8]


_STORY_KEY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"старобел[ьи]ск|старобил[ьи]ск", re.I), "starobelsk"),
    (re.compile(r"совет\s*безопасности.*(?:украин|всу|старобел)", re.I), "un_sc_ukraine"),
    (re.compile(r"великобритан.*совет\s*безопасности|архи\s*юнг", re.I), "uk_un_sc"),
    (re.compile(r"starship|spacex.*starship", re.I), "starship_launch"),
    (re.compile(r"собянин.*беспилот|сбит.*дрон.*москв", re.I), "moscow_drones"),
)


def normalize_story_key(text: str) -> str | None:
    blob = (text or "").lower()
    for pat, key in _STORY_KEY_PATTERNS:
        if pat.search(blob):
            return key
    return None


def dedupe_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove duplicate story paragraphs across blocks (keep first occurrence)."""
    if not isinstance(payload, dict):
        return payload
    seen: set[str] = set()
    blocks = payload.get("blocks")
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            parts = re.split(r"\n\s*\n", str(block.get("digest_text") or "").strip())
            kept: list[str] = []
            for part in parts:
                key = normalize_story_key(part)
                if key and key in seen:
                    continue
                if key:
                    seen.add(key)
                kept.append(part)
            block["digest_text"] = "\n\n".join(kept).strip()
    intro = payload.get("intro_overture")
    if isinstance(intro, dict) and intro.get("digest_text"):
        intro_parts = []
        for part in re.split(r"\n\s*\n", str(intro.get("digest_text"))):
            key = normalize_story_key(part)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            intro_parts.append(part)
        intro["digest_text"] = "\n\n".join(intro_parts).strip()
    return payload


def polish_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """In-place polish of assembled blocks artifact before publish."""
    if not isinstance(payload, dict):
        return payload
    blocks = payload.get("blocks")
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            rid = str(block.get("id") or "")
            events_pool = [
                {"thesis": block.get("digest_text"), "significance_1_10": 10},
            ]
            text = polish_block_prose(
                str(block.get("digest_text") or ""),
                rid,
                events_pool,
            )
            block["digest_text"] = text
    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        intro["digest_text"] = normalize_publication_lexicon(
            str(intro.get("digest_text") or ""),
        )
    tails = payload.get("tails_block")
    if isinstance(tails, dict):
        tails["digest_text"] = normalize_publication_lexicon(
            strip_placeholder_paragraphs(str(tails.get("digest_text") or "")),
        )
    return payload
