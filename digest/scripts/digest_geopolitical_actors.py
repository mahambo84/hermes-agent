#!/usr/bin/env python3
"""Geopolitical actor taxonomy relative to RF interests (opponent / partner / neutral)."""

from __future__ import annotations

import re
from typing import Any

SubjectGroup = str

SUBJECT_GROUPS: dict[SubjectGroup, tuple[str, ...]] = {
    "opponent": (
        "collective west",
        "коллективный запад",
        "western",
        "запад",
        "us ",
        "usa",
        "u.s.",
        "united states",
        "сша",
        "washington",
        "нато",
        "nato",
        "евросоюз",
        "european union",
        " eu ",
        "брussels",
        "брюссель",
        "great britain",
        "великобритан",
        " united kingdom",
        "germany",
        "герман",
        "france",
        "франц",
        "poland",
        "польш",
        "spain",
        "испан",
        "italy",
        "итал",
        "europe",
        "европ",
    ),
    "partner": (
        "csto",
        "odkb",
        "одкб",
        "brics",
        "брикс",
        "sco",
        "шос",
        "belarus",
        "белорус",
        "беларус",
        "kndr",
        "кндр",
        "north korea",
        "china",
        "китай",
        "пекин",
        "india",
        "индия",
        "global south",
        "глобальный юг",
        "мировое большинство",
    ),
    "neutral": (
        " un ",
        "u.n.",
        "оон",
        " united nations",
        "world majority",
        "мирового большинства",
        "неприсоедин",
    ),
}

STANCE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "accusation": ("обвини", "accus", "винил", "blamed"),
    "condemnation": ("осуд", "condemn"),
    "criticism": ("критик", "criticiz"),
    "concern": ("обеспоко", "тревог", "concern"),
    "support": ("поддерж", "support"),
    "approval": ("одобр", "approve"),
    "hope": ("надежд", "hope"),
}

_GROUP_LABELS_RU: dict[SubjectGroup, str] = {
    "opponent": "противники/соперники",
    "partner": "союзники/партнёры",
    "neutral": "нейтральные стороны",
}


def _blob(item: dict[str, Any]) -> str:
    return " ".join(
        [
            str(item.get("thesis") or ""),
            str(item.get("title") or ""),
            " ".join(str(t) for t in (item.get("region_tags") or [])),
        ]
    ).lower()


def classify_geopolitical_actors(text: str) -> list[dict[str, Any]]:
    """Return matched actor groups with entities from free text."""
    low = (text or "").lower()
    matches: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for group, markers in SUBJECT_GROUPS.items():
        for marker in markers:
            if marker not in low:
                continue
            key = (group, marker.strip())
            if key in seen:
                continue
            seen.add(key)
            matches.append(
                {
                    "subject_group": group,
                    "subject_entity": marker.strip(),
                    "confidence": 0.85 if len(marker.strip()) > 4 else 0.7,
                }
            )
    matches.sort(key=lambda m: (-float(m.get("confidence") or 0), str(m.get("subject_entity"))))
    return matches


def classify_subject_group(title: str, source_feed: str = "") -> tuple[str, str]:
    """Back-compat wrapper used by collect_sources."""
    text = f"{title} {source_feed}".lower()
    for group, markers in SUBJECT_GROUPS.items():
        for marker in markers:
            if marker in text:
                return group, marker.strip()
    return "neutral", "unspecified"


def infer_stance_type(title: str, subject_group: str) -> str:
    text = (title or "").lower()
    for stance, markers in STANCE_KEYWORDS.items():
        if any(marker in text for marker in markers):
            return stance
    if subject_group == "opponent":
        return "concern"
    if subject_group == "partner":
        return "support"
    return "concern"


def primary_actor_group(text: str) -> SubjectGroup:
    matches = classify_geopolitical_actors(text)
    if not matches:
        return "neutral"
    return str(matches[0].get("subject_group") or "neutral")


def build_subject_mappings(item: dict[str, Any]) -> list[dict[str, Any]]:
    """Build SubjectMapping rows for an assessment item."""
    text = _blob(item)
    nid = str(item.get("news_id") or "").strip()
    matches = classify_geopolitical_actors(text)[:4]
    if not matches:
        return [
            {
                "news_id": nid,
                "subject_group": "neutral",
                "subject_entity": "unspecified",
                "subject_role": "observer",
                "stance_type": infer_stance_type(text, "neutral"),
                "confidence": 0.5,
            }
        ]
    out: list[dict[str, Any]] = []
    for m in matches:
        group = str(m.get("subject_group") or "neutral")
        out.append(
            {
                "news_id": nid,
                "subject_group": group,
                "subject_entity": str(m.get("subject_entity") or "unspecified"),
                "subject_role": "initiator",
                "stance_type": infer_stance_type(text, group),
                "confidence": float(m.get("confidence") or 0.7),
            }
        )
    return out


def annotate_assessments_with_actors(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        row = dict(it)
        mappings = row.get("subject_mappings")
        if not isinstance(mappings, list) or not mappings:
            row["subject_mappings"] = build_subject_mappings(row)
        group = primary_actor_group(_blob(row))
        row["primary_actor_group"] = group
        entities = [
            str(m.get("subject_entity"))
            for m in (row.get("subject_mappings") or [])
            if isinstance(m, dict) and m.get("subject_entity")
        ]
        row["primary_actor_entities"] = entities[:6]
        out.append(row)
    return out


def summarize_actors_for_block(events: list[dict[str, Any]]) -> str:
    """Compact actor context for LLM block assembly prompts."""
    by_group: dict[str, list[str]] = {"opponent": [], "partner": [], "neutral": []}
    for ev in events:
        if not isinstance(ev, dict):
            continue
        for m in ev.get("subject_mappings") or []:
            if not isinstance(m, dict):
                continue
            g = str(m.get("subject_group") or "neutral")
            ent = str(m.get("subject_entity") or "").strip()
            if ent and ent not in by_group.get(g, []):
                by_group.setdefault(g, []).append(ent)
        if not ev.get("subject_mappings"):
            for m in classify_geopolitical_actors(_blob(ev))[:2]:
                g = str(m.get("subject_group") or "neutral")
                ent = str(m.get("subject_entity") or "").strip()
                if ent and ent not in by_group.get(g, []):
                    by_group.setdefault(g, []).append(ent)
    parts: list[str] = []
    for g in ("opponent", "partner", "neutral"):
        ents = by_group.get(g) or []
        if ents:
            label = _GROUP_LABELS_RU.get(g, g)
            parts.append(f"{label}: {', '.join(ents[:8])}")
    return "; ".join(parts) if parts else "нейтральные/неуточнённые акторы"
