#!/usr/bin/env python3
"""Compare block text quality: legacy polish vs current deterministic vs artifact on disk."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SCRIPTS_DIR.parent / "runtime"
BLOCKS_FILE = RUNTIME_DIR / "digest_blocks_latest.json"
OUT_FILE = RUNTIME_DIR / "digest_polish_modes_compare_latest.json"

_DISCOURSE_RE = re.compile(
    r"(?i)\b(?:при этом|в то же время|на этом фоне|одновременно|вместе с тем)\b"
)
_TEMPLATE_RE = re.compile(
    r"(?i)событие произошло\s+\d{1,2}\s+.*(?:отражает|свидетельствует)"
)
_CONTEXT_UA_RE = re.compile(r"(?i)в контексте украинского конфликта")
_TRUNC_RE = re.compile(r"\b(?:де|досто|не менее)\s*$", re.M)


def _score_text(text: str, *, region_id: str = "") -> dict[str, Any]:
    from digest_content_quality import split_sentences  # noqa: WPS433

    paras = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    max_sents = 0
    for p in paras:
        max_sents = max(max_sents, len(split_sentences(p)))
    return {
        "chars": len(text or ""),
        "paragraphs": len(paras),
        "max_sentences_in_paragraph": max_sents,
        "discourse_connectors": len(_DISCOURSE_RE.findall(text or "")),
        "template_event_lead": bool(_TEMPLATE_RE.search(text or "")),
        "ukraine_context_opener": bool(_CONTEXT_UA_RE.search(text or "")),
        "truncated_tail": bool(_TRUNC_RE.search((text or "")[-40:])),
        "wall_of_text": max_sents > 4 and len(paras) <= 1,
    }


def _legacy_polish(text: str, region_id: str, label: str) -> str:
    """Approximate pre-fix polish (merged paragraphs, 2 connectors, weave on)."""
    from digest_content_quality import (  # noqa: WPS433
        apply_publication_lexicon,
        polish_block_prose,
        strip_verification_boilerplate,
    )

    old_env = {
        "DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS": os.environ.get("DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS"),
        "DIGEST_BLOCK_ONE_THESIS_PER_PARA": os.environ.get("DIGEST_BLOCK_ONE_THESIS_PER_PARA"),
        "DIGEST_BLOCK_NARRATIVE_WEAVE": os.environ.get("DIGEST_BLOCK_NARRATIVE_WEAVE"),
    }
    os.environ["DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS"] = "2"
    os.environ["DIGEST_BLOCK_ONE_THESIS_PER_PARA"] = "0"
    os.environ["DIGEST_BLOCK_NARRATIVE_WEAVE"] = "1"
    try:
        t = strip_verification_boilerplate(text)
        # * Legacy strip_dangling merged all paragraphs — simulate via single-paragraph join
        parts = re.split(r"\n\s*\n", t)
        if len(parts) > 1:
            from digest_content_quality import split_sentences  # noqa: WPS433

            merged = " ".join(split_sentences("\n\n".join(parts)))
            t = merged
        out = polish_block_prose(t, region_id, [{"thesis": t, "significance_1_10": 10}], block_label=label)
        return apply_publication_lexicon(out)
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _current_polish(text: str, region_id: str, label: str) -> str:
    from digest_content_quality import (  # noqa: WPS433
        apply_publication_lexicon,
        polish_block_prose,
        strip_verification_boilerplate,
    )

    t = strip_verification_boilerplate(text)
    out = polish_block_prose(t, region_id, [{"thesis": t, "significance_1_10": 10}], block_label=label)
    return apply_publication_lexicon(out)


def _sample_legacy_2041() -> dict[str, str]:
    """Excerpt shapes from Telegram publish 27.05.2026 20:41 (user report)."""
    return {
        "ukraine_line": (
            "В контексте украинского конфликта: США усилили военную поддержку Украины. "
            "При этом франция вызвала российского посла. В то же время франция выразила обеспокоенность. "
            "На этом фоне также упоминаются связи с Ближним Востоком. При этом в сообщении подчеркивается "
            "важность поддержки Украины. На этом фоне ночью противник атаковал Крым. "
            "ВС России атаковали Днепропетровск — налет носил характер поражения де"
        ),
        "middle_east": (
            "При этом сША и Иран достигли соглашения. В то же время иранское руководство выразило готовность. "
            "При этом на Ближнем Востоке напряженность сохраняется. На этом фоне израиль начал эскалацию. "
            "В то же время израильский военный приказал перемещение населения. Одновременно в переговорах "
            "всплыл новый пункт. На этом фоне бангладеш обратилась к МВФ"
        ),
        "other_world": (
            "Событие произошло 27 мая 2026 года и отражает эскалацию напряженности в отношениях "
            "между Россией и Западом. При этом эфиопия готовится к выборам — досто"
        ),
    }


def _composite_score(metrics: dict[str, Any]) -> int:
    """Lower is better."""
    s = 0
    s += metrics.get("discourse_connectors", 0) * 3
    s += max(0, metrics.get("max_sentences_in_paragraph", 0) - 4) * 5
    s += 20 if metrics.get("wall_of_text") else 0
    s += 15 if metrics.get("template_event_lead") else 0
    s += 10 if metrics.get("ukraine_context_opener") else 0
    s += 25 if metrics.get("truncated_tail") else 0
    s += max(0, 1 - metrics.get("paragraphs", 0)) * 8
    return s


def main() -> int:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    payload: dict[str, Any] = {
        "generated_note": "composite_score: lower is better",
        "modes": ["telegram_2041_sample", "legacy_polish_sim", "current_deterministic", "artifact_on_disk"],
        "regions": {},
        "recommendation": "",
    }

    artifact: dict[str, Any] = {}
    if BLOCKS_FILE.is_file():
        artifact = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))

    samples = _sample_legacy_2041()
    for block in artifact.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "")
        label = str(block.get("label") or rid)
        on_disk = str(block.get("digest_text") or "")
        raw = on_disk
        region_entry: dict[str, Any] = {
            "label": label,
            "scores": {},
            "winner": "",
        }
        modes: dict[str, str] = {
            "telegram_2041_sample": samples.get(rid, ""),
            "legacy_polish_sim": _legacy_polish(raw, rid, label) if raw else "",
            "current_deterministic": _current_polish(raw, rid, label) if raw else "",
            "artifact_on_disk": on_disk,
        }
        ranked: list[tuple[int, str]] = []
        for mode_name, text in modes.items():
            if not text and mode_name != "telegram_2041_sample":
                continue
            metrics = _score_text(text, region_id=rid)
            metrics["composite_score"] = _composite_score(metrics)
            region_entry["scores"][mode_name] = metrics
            if text:
                ranked.append((metrics["composite_score"], mode_name))
        ranked.sort(key=lambda x: x[0])
        region_entry["winner"] = ranked[0][1] if ranked else ""
        region_entry["ranking"] = [f"{name}({score})" for score, name in ranked]
        payload["regions"][rid] = region_entry

    intro_disk = ""
    intro_obj = artifact.get("intro_overture")
    if isinstance(intro_obj, dict):
        intro_disk = str(intro_obj.get("digest_text") or "")
    intro_sample = (
        "— Другие регионы мира: Событие произошло 27 мая 2026 года и отражает эскалацию "
        "напряженности в отношениях между Россией и Западом."
    )
    intro_modes = {
        "telegram_2041_sample": intro_sample,
        "current_deterministic": _current_polish(intro_disk, "intro", "Запевка") if intro_disk else "",
        "artifact_on_disk": intro_disk,
    }
    intro_scores = {}
    intro_ranked: list[tuple[int, str]] = []
    for name, text in intro_modes.items():
        if not text:
            continue
        m = _score_text(text)
        m["composite_score"] = _composite_score(m)
        intro_scores[name] = m
        intro_ranked.append((m["composite_score"], name))
    intro_ranked.sort()
    payload["intro"] = {"scores": intro_scores, "winner": intro_ranked[0][1] if intro_ranked else ""}

    wins_current = sum(
        1
        for r in payload["regions"].values()
        if r.get("winner") == "current_deterministic"
    )
    wins_legacy = sum(
        1 for r in payload["regions"].values() if r.get("winner") == "legacy_polish_sim"
    )
    editorial_debug = RUNTIME_DIR / "digest_blocks_editorial_debug_latest.json"
    editorial_unchanged = 0
    ed: dict[str, Any] = {}
    if editorial_debug.is_file():
        ed = json.loads(editorial_debug.read_text(encoding="utf-8"))
        for st in ed.get("stages") or []:
            if st.get("chars_before") == st.get("chars_after") and st.get("mode") in (
                "critic_editor",
                "single_stage",
            ):
                editorial_unchanged += 1
        payload["editorial_pass"] = {
            "stages": len(ed.get("stages") or []),
            "unchanged_after_llm": editorial_unchanged,
            "critic_pilot_regions": ed.get("critic_pilot_regions"),
        }

    tie_regions = [
        rid
        for rid, r in payload["regions"].items()
        if r.get("winner") in ("legacy_polish_sim", "current_deterministic")
        and r.get("scores", {}).get("current_deterministic", {}).get("paragraphs", 0)
        >= r.get("scores", {}).get("legacy_polish_sim", {}).get("paragraphs", 0)
    ]
    payload["recommendation"] = (
        "Продакшен: rebuild + current_deterministic (DIGEST_BLOCK_ONE_THESIS_PER_PARA=1, "
        "DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS=1). "
        f"LLM critic_editor: отключить (DIGEST_BLOCKS_EDITORIAL_CRITIC=0) — "
        f"{editorial_unchanged} из {len(ed.get('stages') or [])} "
        "стадий без изменения текста. "
        "Опционально: DIGEST_BLOCKS_EDITORIAL=0 для cron (только код) или single_stage для длинных блоков."
    )

    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
