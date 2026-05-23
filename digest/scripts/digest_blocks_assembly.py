#!/usr/bin/env python3
"""По-блочная сборка сводки v2: запевка, регионы, хвосты, заключение РФ."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
BLOCKS_FILE = RUNTIME_DIR / "digest_blocks_latest.json"
MAX_BLOCK_CHARS = 10_000
MAX_INTRO_CHARS = 2500
MAX_CONCLUSION_CHARS = 3000
MIN_BLOCK_CHARS = 80
MIN_BLOCK_EVENTS = 1
LANGUAGE_RU_GOAL = (
    " Весь digest_text — исключительно русский. Переведи факты из JSON на русский. "
    "Anglosaxon тезисы не копируй дословно. Заголовки блоков — по-русски."
)
LANGUAGE_RETRY_SUFFIX = (
    " КРИТИЧНО: весь ответ строго на русском языке. "
    "Никакого английского текста, цитат RSS и заголовков источников без перевода."
)

logger = logging.getLogger(__name__)


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def region_blocks_enabled() -> bool:
    return _truthy("DIGEST_PUBLISH_BY_REGION", "0")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _msk_date_line() -> str:
    now = datetime.now(ZoneInfo("Europe/Moscow"))
    return now.strftime("%d.%m (мск)")


def _region_block_ids() -> list[str]:
    raw = os.environ.get(
        "DIGEST_REGION_BLOCK_ORDER",
        os.environ.get("DIGEST_REGION_BLOCKS", "europe,ukraine,middle_east"),
    ).strip()
    return [x.strip() for x in raw.split(",") if x.strip()]


def load_assessments() -> dict[str, Any]:
    if not ASSESSMENTS_FILE.is_file():
        return {"news_assessments": []}
    return json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))


def load_draft() -> dict[str, Any]:
    if not DRAFT_FILE.is_file():
        return {}
    try:
        return json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _sanitize_block_prose(text: str) -> str:
    """Remove obvious TG/RSS junk from assembled block text."""
    import re

    lines: list[str] = []
    for line in (text or "").splitlines():
        chunk = line.strip()
        if not chunk:
            lines.append("")
            continue
        if re.search(r"War News|Telegram и Max|💙", chunk):
            continue
        if re.match(r"^[\U0001f1e6-\U0001f1ff]{2,}", chunk):
            continue
        lines.append(line)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out


def _strip_sources_and_cites(text: str) -> str:
    from digest_publish_format import (  # noqa: WPS433
        _strip_existing_sources_block,
        strip_inline_citation_markers,
        strip_meta_preamble,
    )

    t = strip_meta_preamble(text or "")
    t = _strip_existing_sources_block(t)
    return strip_inline_citation_markers(t).strip()


def _thesis_fallback(events: list[dict[str, Any]], *, limit: int = 8) -> tuple[str, list[str]]:
    from digest_language_guard import is_russian_thesis  # noqa: WPS433

    parts: list[str] = []
    used: list[str] = []
    for ev in events[:limit]:
        th = str(ev.get("thesis") or "").strip()
        if th and is_russian_thesis(th):
            parts.append(th)
            nid = ev.get("news_id")
            if nid:
                used.append(str(nid))
    return "\n\n".join(parts)[:MAX_BLOCK_CHARS], used


def _assemble_with_language_guard(
    assemble_fn,
    *args,
    events_for_fallback: list[dict[str, Any]] | None = None,
    max_chars: int | None = None,
    **kwargs,
) -> tuple[str, list[str], dict[str, Any]]:
    from digest_language_guard import language_quality_report  # noqa: WPS433

    def _cap(t: str, u: list[str]) -> tuple[str, list[str]]:
        if max_chars and len(t) > max_chars:
            return t[:max_chars], u
        return t, u

    text, used = assemble_fn(*args, **kwargs)
    text, used = _cap(text, used)
    rep = language_quality_report(text)
    if rep.get("language_ok"):
        return text, used, rep

    retry_goal = kwargs.get("goal")
    if retry_goal is not None:
        kwargs = dict(kwargs)
        kwargs["goal"] = retry_goal + LANGUAGE_RETRY_SUFFIX
    text2, used2 = assemble_fn(*args, **kwargs)
    text2, used2 = _cap(text2, used2)
    rep2 = language_quality_report(text2)
    if rep2.get("language_ok"):
        return text2, used2, rep2

    if events_for_fallback:
        fb_text, fb_used = _thesis_fallback(events_for_fallback)
        fb_text, fb_used = _cap(fb_text, fb_used)
        rep_fb = language_quality_report(fb_text)
        if rep_fb.get("language_ok") and fb_text.strip():
            return fb_text, fb_used, rep_fb
    return text2, used2, rep2


def _run_delegate(profile: str, goal: str, context: str) -> dict[str, Any]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import _run_digest_profile_delegate  # noqa: WPS433

    return _run_digest_profile_delegate(
        profile,
        {"goal": goal, "context": context, "toolsets": ["file"]},
    )


def _allowed_event_ids(events: list[dict[str, Any]]) -> set[str]:
    return {str(e.get("news_id")) for e in events if e.get("news_id")}


def _clamp_events_used(used: list[str], events: list[dict[str, Any]]) -> list[str]:
    """Keep only news_id from the regional event pool (LLM sometimes adds foreign ids)."""
    allowed = _allowed_event_ids(events)
    if not allowed:
        return used[:24]
    out: list[str] = []
    for nid in used:
        if nid in allowed and nid not in out:
            out.append(nid)
    if not out:
        out = sorted(allowed)[:24]
    return out


def _strip_out_of_region_paragraphs(
    text: str,
    region_id: str,
    events: list[dict[str, Any]],
) -> str:
    """Remove Africa/Mali paragraphs from non-tail blocks when no such events in pool."""
    import re

    if region_id in ("tails", "other"):
        return text
    africa_in_pool = any(
        re.search(r"\b(мали|африк|сахел)\b", str(e.get("thesis") or ""), re.I) for e in events
    )
    if africa_in_pool:
        return text
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        if re.search(r"\b(мали|африк|сахел)\b", part, re.I):
            continue
        kept.append(part)
    return "\n\n".join(kept).strip() if kept else (text or "").strip()


def _parse_delegate_text(payload_key: str, asm: dict[str, Any]) -> tuple[str, list[str]]:
    payload = asm.get("payload") if isinstance(asm.get("payload"), dict) else {}
    text = _strip_sources_and_cites(str(payload.get("digest_text") or ""))
    used = payload.get("events_used") or []
    if not isinstance(used, list):
        used = []
    text = _sanitize_block_prose(text)
    return text, [str(x) for x in used if x]


def _build_intro_from_blocks(block_summaries: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Deterministic Russian intro from already assembled region blocks."""
    from digest_language_guard import is_russian_digest_text  # noqa: WPS433

    parts: list[str] = []
    used: list[str] = []
    for block in block_summaries:
        label = str(block.get("label") or "").strip()
        raw = str(block.get("digest_text") or "").strip()
        if not raw:
            continue
        chunk = raw.split("\n\n")[0].strip()[:700]
        if len(chunk) < 40 or not is_russian_digest_text(chunk):
            continue
        if label:
            parts.append(f"По линии «{label}» — {chunk}")
        else:
            parts.append(chunk)
        for nid in block.get("events_used") or []:
            if nid and str(nid) not in used:
                used.append(str(nid))
    if not parts:
        return "", []
    intro = "Основная динамика периода: " + " ".join(parts[:3])
    return intro[:MAX_INTRO_CHARS], used[:8]


def _block_excerpts_for_conclusion(block_summaries: list[dict[str, Any]], *, per_block: int = 500) -> str:
    bits: list[str] = []
    for block in block_summaries:
        label = str(block.get("label") or block.get("id") or "").strip()
        text = str(block.get("digest_text") or "").strip()[:per_block]
        if label and text:
            bits.append(f"{label}: {text}")
    return "\n\n".join(bits)[:4000]


def _conclusion_duplicates_blocks(conclusion: str, block_summaries: list[dict[str, Any]]) -> bool:
    low = (conclusion or "").lower()
    for block in block_summaries:
        text = str(block.get("digest_text") or "").strip()
        if len(text) < 180:
            continue
        probe = text[:220].lower()
        if probe and probe in low:
            return True
    return False


def _rf_conclusion_template_fallback(block_summaries: list[dict[str, Any]]) -> str:
    lines = [
        "Для интересов Российской Федерации в данном выпуске выделяются следующие нити.",
    ]
    for block in block_summaries:
        label = str(block.get("label") or block.get("id") or "регион").strip()
        lines.append(
            f"По направлению «{label}» сохраняется повышенная турбулентность; "
            "требуется мониторинг первичных источников и оценка последствий для внешней политики и безопасности РФ."
        )
    lines.append(
        "Сводный вывод: выпуск отражает сочетание региональных кризисных узлов; "
        "для Москвы приоритетны раннее выявление эскалации и опора на верифицированные сигналы."
    )
    return "\n\n".join(lines)[:MAX_CONCLUSION_CHARS]


def _assemble_intro_overture(
    approved: list[dict[str, Any]],
    block_summaries: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
) -> tuple[str, list[str], dict[str, Any]]:
    ranked = sorted(
        approved,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )[:16]
    compact = json.dumps(ranked, ensure_ascii=False)[:10000]
    hints = json.dumps(
        [{"region": b.get("label"), "chars": len(str(b.get("digest_text") or ""))} for b in block_summaries],
        ensure_ascii=False,
    )[:1500]
    goal = (
        "Ты digestEditorAgent. Напиши запевку выпуска военно-политической сводки: "
        "2–4 абзаца живым русским языком о главной динамике периода по всем регионам выпуска. "
        "Без шапки ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА, без даты, без маркеров [N], без ИСТОЧНИКИ, "
        "без перечисления регионов списком. "
        f"Лимит {MAX_INTRO_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )

    def _once(**_kw):
        ctx = f"Режим: {mode}\nКратко по блокам: {hints}\nСобытия JSON:\n{compact}\n"
        asm = _run_delegate("digesteditor", _kw.get("goal", goal), ctx)
        text, used = _parse_delegate_text("digest_text", asm)
        if not used:
            used = [str(e.get("news_id")) for e in ranked[:8] if e.get("news_id")]
        return text[:MAX_INTRO_CHARS], used

    return _assemble_with_language_guard(_once, goal=goal, max_chars=MAX_INTRO_CHARS)


def _assemble_block_text(
    region_id: str,
    label: str,
    events: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
) -> tuple[str, list[str], dict[str, Any]]:
    compact = json.dumps(events[:24], ensure_ascii=False)[:14000]
    goal = (
        f"Ты digestAssemblerAgent. Собери связный русский текст блока «{label}» военно-политической сводки. "
        f"Только события региона {region_id}. Без маркированного списка, без индексов [N], без блока ИСТОЧНИКИ. "
        "На каждый факт: кто, что сделал/произошло, когда (если есть в данных), контекст и значение — "
        "не одно предложение-заглушка. "
        f"Лимит {MAX_BLOCK_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON одной строкой: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )

    def _once(**_kw):
        g = _kw.get("goal", goal)
        ctx = f"Режим: {mode}\nРегион: {label}\nСобытия JSON:\n{compact}\n"
        asm = _run_delegate("digestassembler", g, ctx)
        text, used = _parse_delegate_text("digest_text", asm)
        if not used:
            used = [str(e.get("news_id")) for e in events if e.get("news_id")]
        used = _clamp_events_used(used, events)[:24]
        text = _strip_out_of_region_paragraphs(text, region_id, events)
        if len(text) < MIN_BLOCK_CHARS and events:
            text, used = _thesis_fallback(events)
            used = _clamp_events_used(used, events)
        return text[:MAX_BLOCK_CHARS], used[:24]

    return _assemble_with_language_guard(_once, goal=goal, events_for_fallback=events)


def _assemble_tails_block(
    events: list[dict[str, Any]],
    *,
    mode: str,
) -> tuple[str, list[str], dict[str, Any]]:
    from digest_region_classifier import TAILS_BLOCK_LABEL  # noqa: WPS433

    if not events:
        return "", [], {"language_ok": True, "language_alerts": []}

    goal = (
        f"Ты digestAssemblerAgent. Собери блок «{TAILS_BLOCK_LABEL}»: события вне основных регионов. "
        "Связный русский текст, без [N], без ИСТОЧНИКИ, без списка маркерами. "
        f"Лимит {MAX_BLOCK_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    compact = json.dumps(events[:20], ensure_ascii=False)[:12000]

    def _once(**_kw):
        g = _kw.get("goal", goal)
        ctx = f"Режим: {mode}\nСобытия JSON:\n{compact}\n"
        asm = _run_delegate("digestassembler", g, ctx)
        text, used = _parse_delegate_text("digest_text", asm)
        used = _clamp_events_used(used, events)[:20]
        if len(text) < MIN_BLOCK_CHARS:
            text, used = _thesis_fallback(events, limit=10)
            used = _clamp_events_used(used, events)
        return text[:MAX_BLOCK_CHARS], used[:20]

    return _assemble_with_language_guard(_once, goal=goal, events_for_fallback=events)


def _assemble_rf_conclusion(
    all_events: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
    block_summaries: list[dict[str, Any]],
) -> tuple[str, list[str], dict[str, Any]]:
    ranked = sorted(
        all_events,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )[:20]
    excerpts = _block_excerpts_for_conclusion(block_summaries)
    goal = (
        "Ты digestEditorAgent. Напиши заключительный блок ЗАКЛЮЧЕНИЕ для интересов Российской Федерации. "
        "Сначала 3–5 конкретных нитей данного выпуска (регионы, акторы, риски), затем связка с интересами РФ. "
        "Не копируй дословно тексты региональных блоков — только синтез и вывод. "
        "Без индексов [N], без ИСТОЧНИКИ, без шапки ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА. "
        f"Лимит {MAX_CONCLUSION_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )

    def _once(**_kw):
        g = _kw.get("goal", goal)
        ctx = f"Режим: {mode}\nКраткие выдержки блоков выпуска:\n{excerpts}\n"
        ed = _run_delegate("digesteditor", g, ctx)
        text, used = _parse_delegate_text("digest_text", ed)
        used = used[:8]
        if not used:
            for block in block_summaries:
                for nid in block.get("events_used") or []:
                    if nid and str(nid) not in used:
                        used.append(str(nid))
                    if len(used) >= 8:
                        break
        if _conclusion_duplicates_blocks(text, block_summaries):
            text = _rf_conclusion_template_fallback(block_summaries)
        used = []  # * Заключение без повторного списка источников — URL уже в региональных блоках
        return text[:MAX_CONCLUSION_CHARS], used

    return _assemble_with_language_guard(_once, goal=goal, max_chars=MAX_CONCLUSION_CHARS)


def write_blocks_artifact(payload: dict[str, Any]) -> Path:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    BLOCKS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return BLOCKS_FILE


def run_blocks_assembly(mode: str | None = None) -> dict[str, Any]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import filter_approved_assessments  # noqa: WPS433
    from digest_language_guard import apply_language_fields  # noqa: WPS433
    from digest_region_classifier import (  # noqa: WPS433
        REGION_LABELS,
        TAILS_BLOCK_ID,
        TAILS_BLOCK_LABEL,
        _OTHER_ID,
        group_by_region,
    )

    assessments = load_assessments()
    draft = load_draft()
    digest_mode = mode or os.environ.get("HERMES_DIGEST_MODE", "daily")
    items = assessments.get("news_assessments") or []
    approved = filter_approved_assessments(items if isinstance(items, list) else [])
    if not approved:
        out = {"status": "error", "reason": "no_approved_assessments", "generated_at_utc": _utc_now_iso()}
        write_blocks_artifact(out)
        return out

    region_ids = _region_block_ids()
    groups = group_by_region(approved, region_ids=region_ids)

    blocks_out: list[dict[str, Any]] = []
    alerts: list[str] = []

    for rid in region_ids:
        label = REGION_LABELS.get(rid, rid)
        evs = groups.get(rid) or []
        if len(evs) < MIN_BLOCK_EVENTS:
            alerts.append(f"block_skipped_empty:{rid}")
            continue
        try:
            text, used, lang = _assemble_block_text(rid, label, evs, mode=digest_mode, draft=draft)
        except Exception as exc:
            logger.exception("block assembly failed %s", rid)
            alerts.append(f"block_failed:{rid}:{exc}")
            continue
        if not lang.get("language_ok"):
            alerts.append(f"block_language_rejected:{rid}")
            continue
        if len(text) < MIN_BLOCK_CHARS:
            alerts.append(f"block_short:{rid}")
        blocks_out.append(
            apply_language_fields(
                {
                    "id": rid,
                    "label": label,
                    "digest_text": text,
                    "events_used": used,
                    "event_count": len(evs),
                },
                text,
            )
        )

    intro_text, intro_used, intro_lang = _assemble_intro_overture(
        approved,
        blocks_out,
        mode=digest_mode,
        draft=draft,
    )
    intro_text = intro_text[:MAX_INTRO_CHARS]
    if not intro_lang.get("language_ok") or not intro_text.strip():
        alerts.append("intro_language_rejected")
        intro_text, intro_used = _build_intro_from_blocks(blocks_out)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        intro_lang = language_quality_report(intro_text)
        if not intro_lang.get("language_ok"):
            intro_text = ""
            intro_used = []

    other_evs = groups.get(_OTHER_ID) or []
    tails_block: dict[str, Any] | None = None
    if len(other_evs) >= MIN_BLOCK_EVENTS:
        try:
            t_text, t_used, t_lang = _assemble_tails_block(other_evs, mode=digest_mode)
            if t_lang.get("language_ok") and len(t_text) >= MIN_BLOCK_CHARS:
                tails_block = apply_language_fields(
                    {
                        "id": TAILS_BLOCK_ID,
                        "label": TAILS_BLOCK_LABEL,
                        "digest_text": t_text,
                        "events_used": t_used,
                        "event_count": len(other_evs),
                    },
                    t_text,
                )
            else:
                alerts.append("tails_language_rejected")
        except Exception as exc:
            logger.exception("tails assembly failed")
            alerts.append(f"tails_failed:{exc}")

    all_for_conclusion = blocks_out + ([tails_block] if tails_block else [])
    conclusion_text, conclusion_used, con_lang = _assemble_rf_conclusion(
        approved,
        mode=digest_mode,
        draft=draft,
        block_summaries=all_for_conclusion,
    )
    conclusion_text = conclusion_text[:MAX_CONCLUSION_CHARS]
    if _conclusion_duplicates_blocks(conclusion_text, all_for_conclusion):
        alerts.append("conclusion_block_paste_rejected")
        conclusion_text = _rf_conclusion_template_fallback(all_for_conclusion)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        con_lang = language_quality_report(conclusion_text)
    if not con_lang.get("language_ok"):
        alerts.append("conclusion_language_rejected")
        from digest_language_guard import language_quality_report  # noqa: WPS433

        conclusion_text = _rf_conclusion_template_fallback(all_for_conclusion)
        con_lang = language_quality_report(conclusion_text)

    status = "ok" if blocks_out else "error"
    if status == "ok" and alerts:
        status = "degraded"

    payload: dict[str, Any] = {
        "status": status,
        "version": "v2",
        "language_policy": {
            "required": "ru",
            "enforce_before_publish": True,
        },
        "generated_at_utc": _utc_now_iso(),
        "digest_mode": digest_mode,
        "pipeline": "digest_blocks_assembly",
        "header": {
            "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
            "date_msk": _msk_date_line(),
        },
        "intro_overture": apply_language_fields(
            {
                "digest_text": intro_text,
                "events_used": intro_used,
            },
            intro_text,
        ),
        "blocks": blocks_out,
        "tails_block": tails_block,
        "rf_conclusion": apply_language_fields(
            {
                "digest_text": conclusion_text,
                "events_used": conclusion_used,
            },
            conclusion_text,
        ),
        "stats": {
            "approved_count": len(approved),
            "other_region_count": len(other_evs),
            "blocks_published": len(blocks_out),
            "tails_published": 1 if tails_block else 0,
        },
        "alerts": alerts,
    }
    write_blocks_artifact(payload)
    return payload


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not region_blocks_enabled():
        print(json.dumps({"status": "skipped", "reason": "DIGEST_PUBLISH_BY_REGION disabled"}, ensure_ascii=False))
        return 0
    if not ASSESSMENTS_FILE.is_file():
        print(json.dumps({"status": "error", "reason": "missing_news_assessments"}, ensure_ascii=False))
        return 1

    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], default=None)
    args = parser.parse_args()
    try:
        summary = run_blocks_assembly(args.mode)
    except Exception as exc:
        logger.exception("digest_blocks_assembly failed")
        write_blocks_artifact(
            {"status": "error", "error": str(exc), "generated_at_utc": _utc_now_iso()},
        )
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1
    print("\n## DIGEST_BLOCKS_ASSEMBLY\n" + json.dumps(summary, ensure_ascii=False, indent=2) + "\n", flush=True)
    return 0 if summary.get("status") in ("ok", "degraded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
