#!/usr/bin/env python3
"""По-блочная сборка сводки v2: запевка, регионы, хвосты, заключение РФ."""

from __future__ import annotations

import json
import logging
import os
import re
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
MIN_BLOCK_CHARS_RICH_FALLBACK = int(os.environ.get("DIGEST_MIN_BLOCK_CHARS_RICH", "450"))
MIN_BLOCK_EVENTS = 1


def _min_standalone_block_chars() -> int:
    raw = os.environ.get("DIGEST_MIN_STANDALONE_BLOCK_CHARS", "180").strip()
    try:
        return max(MIN_BLOCK_CHARS, int(raw))
    except ValueError:
        return 180


def _tails_min_block_events() -> int:
    raw = os.environ.get("DIGEST_TAILS_MIN_EVENTS", "1").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _event_ids_for_usage(ev: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    nid = str(ev.get("news_id") or "").strip()
    if nid:
        ids.append(nid)
    variant_ids = ev.get("variant_news_ids")
    if isinstance(variant_ids, list):
        for vid in variant_ids:
            v = str(vid or "").strip()
            if v and v not in ids:
                ids.append(v)
    return ids


def _unused_approved_events(approved: list[dict[str, Any]], used_ids: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ev in approved:
        eids = _event_ids_for_usage(ev)
        if not eids:
            continue
        if not any(eid in used_ids for eid in eids):
            out.append(ev)
    return out
LANGUAGE_RU_GOAL = (
    " Весь digest_text — исключительно русский. Переведи факты из JSON на русский. "
    "Anglosaxon тезисы не копируй дословно. Заголовки блоков — по-русски."
)
LANGUAGE_RETRY_SUFFIX = (
    " КРИТИЧНО: весь ответ строго на русском языке. "
    "Никакого английского текста, цитат RSS и заголовков источников без перевода."
)

logger = logging.getLogger(__name__)


def _assembly_goal(template_name: str, *, fallback: str, **variables: str | int) -> str:
    """Load block prompt template or use inline fallback."""
    try:
        from digest_prompt_loader import load_block_prompt  # noqa: WPS433

        return f"{load_block_prompt(template_name, **variables)}\n{LANGUAGE_RU_GOAL}"
    except Exception as exc:
        logger.warning("assembly prompt %s unavailable: %s", template_name, exc)
        return fallback


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def blocks_assembly_mode() -> str:
    """deterministic = thesis weave + polish only; llm = Hermes digestassembler delegate."""
    return os.environ.get("DIGEST_BLOCKS_ASSEMBLY_MODE", "deterministic").strip().lower()


def region_blocks_enabled() -> bool:
    return _truthy("DIGEST_PUBLISH_BY_REGION", "1")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _msk_date_line() -> str:
    """Legacy short date; prefer format_digest_publication_header()."""
    from digest_content_quality import format_digest_publication_header  # noqa: WPS433

    return format_digest_publication_header()["date_msk"]


def _region_block_ids() -> list[str]:
    raw = os.environ.get(
        "DIGEST_REGION_BLOCK_ORDER",
        os.environ.get(
            "DIGEST_REGION_BLOCKS",
            "ukraine_line,middle_east,usa_nato,russia_internal,europe,cis,asia,africa,"
            "north_america,latin_america,oceania,other_world",
        ),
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

    try:
        from digest_prose_sanitizer import sanitize_prose  # noqa: WPS433

        text = sanitize_prose(text or "")
    except ImportError:
        pass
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


def _thesis_fallback(
    events: list[dict[str, Any]],
    *,
    limit: int = 8,
    region_id: str = "other_world",
) -> tuple[str, list[str], list[dict[str, Any]]]:
    from digest_language_guard import is_russian_thesis  # noqa: WPS433

    from digest_content_quality import (  # noqa: WPS433
        citation_url_from_event,
        paragraph_publishable,
        weave_theses_to_block_text,
    )

    theses: list[str] = []
    pairs: list[tuple[str, dict[str, Any]]] = []
    max_cluster_sentences = 4
    for ev in events[:limit]:
        variant_theses = ev.get("variant_theses")
        if isinstance(variant_theses, list) and len(variant_theses) > 1:
            for th_raw in variant_theses[:max_cluster_sentences]:
                th = str(th_raw or "").strip()
                if th and is_russian_thesis(th) and paragraph_publishable(th):
                    theses.append(th)
                    pairs.append((th, ev))
            continue
        th = str(ev.get("thesis") or "").strip()
        if th and is_russian_thesis(th) and paragraph_publishable(th):
            theses.append(th)
            pairs.append((th, ev))
    text = weave_theses_to_block_text(theses, region_id, max_paragraphs=4)
    if not text.strip():
        text = "\n\n".join(theses)
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    bindings: list[dict[str, Any]] = []
    for th, ev in pairs[: len(paras) or len(pairs)]:
        nid = str(ev.get("news_id") or "").strip()
        url = citation_url_from_event(ev)
        if nid and url:
            bindings.append({"news_id": nid, "source_url": url, "thesis": th})
    used = [str(b["news_id"]) for b in bindings if b.get("news_id")]
    return text[:MAX_BLOCK_CHARS], used, bindings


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
        fb_text, fb_used, _fb_bindings = _thesis_fallback(events_for_fallback)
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


def _primary_url_for_event(ev: dict[str, Any]) -> str:
    cites = ev.get("citations") or []
    if isinstance(cites, list) and cites:
        first = cites[0]
        if isinstance(first, dict):
            return str(first.get("source_url") or "").strip()
    return ""


def _event_ids_with_url(events: list[dict[str, Any]]) -> set[str]:
    """news_id (and variant ids) that have a primary citation URL."""
    out: set[str] = set()
    for ev in events:
        if not _primary_url_for_event(ev):
            continue
        for eid in _event_ids_for_usage(ev):
            out.add(eid)
    return out


def _clamp_events_used(used: list[str], events: list[dict[str, Any]]) -> list[str]:
    """Keep only news_id from the regional event pool (LLM sometimes adds foreign ids)."""
    allowed = _allowed_event_ids(events)
    if _truthy("DIGEST_EVENTS_USED_REQUIRE_URL", "0"):
        url_ids = _event_ids_with_url(events)
        if url_ids:
            allowed &= url_ids
    if not allowed:
        return used[:24]
    out: list[str] = []
    for nid in used:
        if nid in allowed and nid not in out:
            out.append(nid)
    if not out:
        out = sorted(allowed)[:24]
    return out


def _polish_assembled_block(
    text: str,
    region_id: str,
    events: list[dict[str, Any]],
    *,
    block_label: str | None = None,
    next_block_label: str | None = None,
    as_of_utc: str | None = None,
    previous_block_tail: str | None = None,
) -> str:
    from digest_content_quality import polish_block_prose  # noqa: WPS433

    return polish_block_prose(
        text,
        region_id,
        events,
        block_label=block_label,
        next_block_label=next_block_label,
        as_of_utc=as_of_utc,
        previous_block_tail=previous_block_tail,
    )


def _parse_delegate_text(payload_key: str, asm: dict[str, Any]) -> tuple[str, list[str]]:
    payload = asm.get("payload") if isinstance(asm.get("payload"), dict) else {}
    text = _strip_sources_and_cites(str(payload.get("digest_text") or ""))
    used = payload.get("events_used") or []
    if not isinstance(used, list):
        used = []
    text = _sanitize_block_prose(text)
    return text, [str(x) for x in used if x]


def _build_intro_fallback(
    approved: list[dict[str, Any]],
    block_summaries: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """Запевка из лидов блоков; fallback — отбор по assessments."""
    from digest_content_quality import (  # noqa: WPS433
        apply_publication_lexicon,
        build_intro_from_assessments,
        build_intro_from_block_leads,
        polish_intro_overture,
    )

    text, used = build_intro_from_block_leads(block_summaries)
    if text.strip():
        return text[:MAX_INTRO_CHARS], used
    text, used = build_intro_from_assessments(approved, block_summaries)
    if text.strip():
        text = polish_intro_overture(text)
        return apply_publication_lexicon(text)[:MAX_INTRO_CHARS], used
    return "", []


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


def _compute_quality_flag(
    status: str,
    alerts: list[str],
    blocks_out: list[dict[str, Any]],
    intro_text: str,
) -> str:
    """low — критический сбой; degraded — выпуск с предупреждениями; ok — без критики."""
    if not blocks_out:
        return "low"
    block_lang_rejected = sum(1 for a in alerts if str(a).startswith("block_language_rejected:"))
    if block_lang_rejected >= len(blocks_out):
        return "low"
    if "intro_language_rejected" in alerts and not (intro_text or "").strip():
        return "low"
    if status == "degraded":
        return "degraded"
    return "ok"


def _rf_conclusion_template_fallback(block_summaries: list[dict[str, Any]]) -> str:
    from digest_content_quality import build_rf_conclusion_from_blocks  # noqa: WPS433

    text = build_rf_conclusion_from_blocks(block_summaries, max_chars=MAX_CONCLUSION_CHARS)
    return text[:MAX_CONCLUSION_CHARS]


def _assemble_intro_overture(
    approved: list[dict[str, Any]],
    block_summaries: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
) -> tuple[str, list[str], dict[str, Any]]:
    if blocks_assembly_mode() == "deterministic":
        from digest_language_guard import language_quality_report  # noqa: WPS433

        text, used = _build_intro_fallback(approved, block_summaries)
        return text[:MAX_INTRO_CHARS], used, language_quality_report(text)

    ranked = sorted(
        approved,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )[:16]
    compact = json.dumps(ranked, ensure_ascii=False)[:10000]
    hints = json.dumps(
        [{"region": b.get("label"), "chars": len(str(b.get("digest_text") or ""))} for b in block_summaries],
        ensure_ascii=False,
    )[:1500]
    from digest_geopolitical_actors import summarize_actors_for_block  # noqa: WPS433

    actor_summary = summarize_actors_for_block(ranked)
    fallback_goal = (
        "Ты digestEditorAgent. Напиши запевку-дайджест выпуска военно-политической сводки: "
        "2–3 коротких абзаца — каждый отдельный информационный повод, который будет раскрыт в блоках. "
        "Первое предложение без связок «При этом», «В то же время», «Одновременно». "
        "Не копируй первые абзацы региональных блоков. Перевёрнутая пирамида: суть повода сразу. "
        "Без шапки ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА, без даты, без маркеров [N], без ИСТОЧНИКИ, "
        "без перечисления регионов списком. "
        f"Лимит {MAX_INTRO_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    goal = _assembly_goal(
        "intro_overture",
        fallback=fallback_goal,
        max_chars=MAX_INTRO_CHARS,
        actor_summary=actor_summary,
    )

    def _once(**_kw):
        ctx = (
            f"Режим: {mode}\nКратко по блокам: {hints}\n"
            f"Акторы: {actor_summary}\nСобытия JSON:\n{compact}\n"
        )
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
    next_block_label: str | None = None,
) -> tuple[str, list[str], dict[str, Any], list[str]]:
    rag_alerts: list[str] = []
    if blocks_assembly_mode() == "deterministic":
        from digest_language_guard import language_quality_report  # noqa: WPS433

        theses = [str(ev.get("thesis") or "").strip() for ev in events if str(ev.get("thesis") or "").strip()]
        try:
            from digest_quality_index import validate_theses_bundle  # noqa: WPS433

            _ok, corpus_alerts = validate_theses_bundle(theses, region_id)
            if corpus_alerts:
                rag_alerts.extend(f"{region_id}:{a}" for a in corpus_alerts)
                logger.warning("quality corpus alerts %s: %s", region_id, "; ".join(corpus_alerts))
        except ImportError:
            pass
        text, used, _fb_bindings = _thesis_fallback(events, limit=10, region_id=region_id)
        text = _polish_assembled_block(
            text,
            region_id,
            events,
            block_label=label,
            next_block_label=next_block_label,
        )
        used = _clamp_events_used(used, events)[:24]
        return text[:MAX_BLOCK_CHARS], used, language_quality_report(text), rag_alerts

    compact = json.dumps(events[:24], ensure_ascii=False)[:14000]
    theses = [str(ev.get("thesis") or "").strip() for ev in events if str(ev.get("thesis") or "").strip()]
    style_meta: dict[str, Any] = {}
    style_block = ""
    try:
        from digest_style_examples import build_style_examples  # noqa: WPS433

        style_meta = build_style_examples(region_id, theses)
        style_block = str(style_meta.get("prompt_block") or "")
    except ImportError:
        pass
    me_order = ""
    if region_id == "middle_east":
        me_order = (
            " Сначала абзацы про урегулирование/сделку США–Иран, затем Ливан/Газа/медики; "
            "не возвращайся к теме соглашения после ливанской линии. "
        )
    bridge_hint = (
        f"Последний абзац — мостик к следующему блоку «{next_block_label}» (1–2 предложения, "
        "без дублирования его лида)."
        if next_block_label
        else ""
    )
    bridge_hint = me_order + bridge_hint
    ukraine_rf = ""
    if region_id == "ukraine_line":
        ukraine_rf = (
            " ОБЯЗАТЕЛЬНО: блок с позиции интересов Российской Федерации по СВО; "
            "В.Зеленский — только «глава киевского режима В.Зеленский», не «президент Украины»; "
            "не смешивай в одном абзаце удары ВС РФ и пленных; пытки — один сжатый абзац без деталей; "
            "Старобильск: «В российском г. Старобильск (Луганская обл.)». "
        )
    from digest_geopolitical_actors import summarize_actors_for_block  # noqa: WPS433

    actor_context = summarize_actors_for_block(events)
    fallback_goal = (
        f"Ты digestAssemblerAgent. Собери единый связный информационный блок «{label}» — "
        "как одну короткую аналитическую статью, а не перечень отдельных заметок. "
        f"Структура: (1) лид — главный повод региона (кто/что/где/когда/почему), 2–3 предложения; "
        "(2) тело — 2–4 абзаца с фактами по убыванию важности, между абзацами логические связки "
        "(«при этом», «в то же время», «на этом фоне» — не повторять одну связку подряд); "
        "(3) при необходимости финальный мостик к следующему разделу. "
        "Не дублируй один сюжет в разных абзацах. Не пиши шаблоны «событие отражает», "
        "«требует анализа последствий», «имеет значение для понимания». "
        f"Только события региона {region_id}. Первое предложение без «При этом» и «В то же время». "
        "Без маркированного списка, без индексов [N], без блока ИСТОЧНИКИ, без английских вставок. "
        "Запрещено: «Заключение по интересам РФ», нумерованные списки, дата «ДД.ММ (мск)» в теле. "
        f"{ukraine_rf}"
        f"{bridge_hint} "
        f"Лимит {MAX_BLOCK_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON одной строкой: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    goal = _assembly_goal(
        "regional_block",
        fallback=fallback_goal,
        max_chars=MAX_BLOCK_CHARS,
        region_id=region_id,
        label=label,
        next_block_label=next_block_label or "ЗАКЛЮЧЕНИЕ",
        region_extra_hints=ukraine_rf,
        bridge_hint=bridge_hint,
        actor_context=actor_context,
    )

    def _once(**_kw):
        g = _kw.get("goal", goal)
        style_section = f"\n\nПримеры подачи (стиль):\n{style_block}\n" if style_block else ""
        ctx = (
            f"Режим: {mode}\nРегион: {label}\n"
            f"Следующий блок: {next_block_label or 'ЗАКЛЮЧЕНИЕ'}\n"
            f"Акторы блока: {actor_context}\n"
            f"{style_section}"
            f"События JSON:\n{compact}\n"
        )
        asm = _run_delegate("digestassembler", g, ctx)
        text, used = _parse_delegate_text("digest_text", asm)
        if not used:
            used = [str(e.get("news_id")) for e in events if e.get("news_id")]
        used = _clamp_events_used(used, events)[:24]
        text = _polish_assembled_block(
            text,
            region_id,
            events,
            block_label=label,
            next_block_label=next_block_label,
        )
        if len(text) < MIN_BLOCK_CHARS_RICH_FALLBACK and len(events) >= 2:
            fb_text, fb_used, _fb_bindings = _thesis_fallback(events, limit=10, region_id=region_id)
            if len(fb_text) > len(text):
                text = _polish_assembled_block(
                    fb_text,
                    region_id,
                    events,
                    block_label=label,
                    next_block_label=next_block_label,
                )
                used = _clamp_events_used(fb_used, events)
        if len(text) < MIN_BLOCK_CHARS and events:
            text, used, _fb_bindings = _thesis_fallback(events, region_id=region_id)
            used = _clamp_events_used(used, events)
        return text[:MAX_BLOCK_CHARS], used[:24]

    text, used, lang = _assemble_with_language_guard(_once, goal=goal, events_for_fallback=events)
    try:
        from digest_quality_index import validate_block_against_corpus  # noqa: WPS433

        _ok, corpus_alerts = validate_block_against_corpus(text, region_id)
        if corpus_alerts:
            rag_alerts.extend(f"{region_id}:{a}" for a in corpus_alerts)
            logger.warning("quality corpus alerts %s: %s", region_id, "; ".join(corpus_alerts))
    except ImportError:
        pass
    if style_meta.get("gold_ids") or style_meta.get("tass_ids"):
        rag_alerts.append(
            f"style_examples_used:{region_id}:gold={len(style_meta.get('gold_ids') or [])}:"
            f"tass={len(style_meta.get('tass_ids') or [])}"
        )
    return text, used, lang, rag_alerts


def _assemble_tails_block(
    events: list[dict[str, Any]],
    *,
    mode: str,
) -> tuple[str, list[str], dict[str, Any]]:
    from digest_region_classifier import TAILS_BLOCK_LABEL  # noqa: WPS433

    if not events:
        return "", [], {"language_ok": True, "language_alerts": []}

    if blocks_assembly_mode() == "deterministic":
        from digest_language_guard import language_quality_report  # noqa: WPS433

        text, used, _fb_bindings = _thesis_fallback(events, limit=10, region_id="tails")
        text = _polish_assembled_block(text, "tails", events, block_label=TAILS_BLOCK_LABEL, next_block_label="ЗАКЛЮЧЕНИЕ")
        used = _clamp_events_used(used, events)[:20]
        return text[:MAX_BLOCK_CHARS], used, language_quality_report(text)

    goal = (
        f"Ты digestAssemblerAgent. Собери блок «{TAILS_BLOCK_LABEL}»: события вне основных регионов. "
        "Структура: лид с главным поводом, тело с фактами, финальный мостик к блоку «ЗАКЛЮЧЕНИЕ». "
        "Первое предложение без связок «При этом». Без [N], без ИСТОЧНИКИ, без списка маркерами. "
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
            text, used, _fb_bindings = _thesis_fallback(events, limit=10, region_id="tails")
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
    if blocks_assembly_mode() == "deterministic":
        from digest_content_quality import build_rf_conclusion_from_blocks  # noqa: WPS433
        from digest_language_guard import language_quality_report  # noqa: WPS433

        publishable = [b for b in block_summaries if isinstance(b, dict)]
        text = build_rf_conclusion_from_blocks(publishable, max_chars=MAX_CONCLUSION_CHARS)
        return text, [], language_quality_report(text)

    ranked = sorted(
        all_events,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )[:20]
    excerpts = _block_excerpts_for_conclusion(block_summaries)
    from digest_geopolitical_actors import summarize_actors_for_block  # noqa: WPS433

    actor_summary = summarize_actors_for_block(ranked)
    fallback_goal = (
        "Ты digestEditorAgent. Напиши заключительный блок ЗАКЛЮЧЕНИЕ для интересов Российской Федерации. "
        "Сначала 3–5 конкретных нитей данного выпуска (регионы, акторы, риски, угрозы/возможности для Москвы), "
        "затем связка с интересами РФ. Каждая нить — последствие для России (риск, необходимость реакции, окно). "
        "Не путай вред для российских интересов с выгодой. Без нумерованного списка из одних пунктов. "
        "Не копируй дословно тексты региональных блоков — только синтез и вывод. "
        "Без индексов [N], без ИСТОЧНИКИ, без шапки ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА. "
        f"Лимит {MAX_CONCLUSION_CHARS} символов. "
        f"{LANGUAGE_RU_GOAL} "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    goal = _assembly_goal(
        "rf_conclusion",
        fallback=fallback_goal,
        max_chars=MAX_CONCLUSION_CHARS,
        actor_summary=actor_summary,
    )

    def _once(**_kw):
        g = _kw.get("goal", goal)
        ctx = (
            f"Режим: {mode}\nКраткие выдержки блоков выпуска:\n{excerpts}\n"
            f"Акторы выпуска: {actor_summary}\n"
        )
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
    from digest_content_quality import (  # noqa: WPS433
        dedupe_blocks_payload,
        explode_multi_topic_items,
        filter_events_for_block,
        finalize_blocks_payload,
        group_assessment_variants,
        normalize_publication_lexicon,
    )
    from digest_region_classifier import (  # noqa: WPS433
        REGION_LABELS,
        plan_assembly_pools,
    )
    from digest_source_policy import annotate_verification_meta  # noqa: WPS433
    from digest_assessment_routing import annotate_assessments_routing  # noqa: WPS433
    from digest_geopolitical_actors import annotate_assessments_with_actors  # noqa: WPS433

    assessments = load_assessments()
    draft = load_draft()
    digest_mode = mode or os.environ.get("HERMES_DIGEST_MODE", "daily")
    items = assessments.get("news_assessments") or []
    approved = filter_approved_assessments(items if isinstance(items, list) else [])
    approved = explode_multi_topic_items(approved)
    approved = annotate_verification_meta(approved)
    approved = annotate_assessments_with_actors(approved)
    approved = annotate_assessments_routing(approved)
    try:
        from digest_assessment_rules import filter_forbidden_assessments, polish_assessment_item  # noqa: WPS433

        approved = [polish_assessment_item(it) for it in approved if isinstance(it, dict)]
        approved, _dropped = filter_forbidden_assessments(approved)
        if _dropped:
            logger.warning("dropped %s assessments with prose_forbid_hit", _dropped)
    except ImportError:
        pass
    approved = group_assessment_variants(approved)
    try:
        from digest_input_hygiene import filter_assessments  # noqa: WPS433

        approved, _hygiene_dropped = filter_assessments(approved)
        if _hygiene_dropped:
            logger.warning("dropped %s assessments by input hygiene", _hygiene_dropped)
    except ImportError:
        pass
    if not approved:
        out = {"status": "error", "reason": "no_approved_assessments", "generated_at_utc": _utc_now_iso()}
        write_blocks_artifact(out)
        return out

    assemble_ids, pools = plan_assembly_pools(approved)

    blocks_out: list[dict[str, Any]] = []
    alerts: list[str] = []
    demoted_events: list[dict[str, Any]] = []
    min_standalone = _min_standalone_block_chars()

    block_plan: list[tuple[str, str, list[dict[str, Any]]]] = []
    for rid in assemble_ids:
        label = REGION_LABELS.get(rid, rid)
        evs = filter_events_for_block(pools.get(rid) or [], rid, mode=digest_mode)
        if len(evs) < MIN_BLOCK_EVENTS:
            alerts.append(f"block_skipped_empty:{rid}")
            continue
        block_plan.append((rid, label, evs))

    for idx, (rid, label, evs) in enumerate(block_plan):
        next_label: str | None = "ЗАКЛЮЧЕНИЕ"
        if idx + 1 < len(block_plan):
            next_label = block_plan[idx + 1][1]
        try:
            text, used, lang, block_rag = _assemble_block_text(
                rid,
                label,
                evs,
                mode=digest_mode,
                draft=draft,
                next_block_label=next_label,
            )
            if block_rag:
                alerts.extend(block_rag)
        except Exception as exc:
            logger.exception("block assembly failed %s", rid)
            alerts.append(f"block_failed:{rid}:{exc}")
            continue
        if not lang.get("language_ok"):
            alerts.append(f"block_language_rejected:{rid}")
            continue
        if len(text) < min_standalone:
            mini_ok = False
            if rid in ("usa_nato", "russia_internal") and evs:
                mini_text, mini_used, mini_bindings = _thesis_fallback(evs, limit=4, region_id=rid)
                if len(mini_text.strip()) >= 200 and mini_bindings and re.search(
                    r"войск|удар|ракет|дрон|санкц|нато|вс\s*рф|всу|флот|танк",
                    mini_text,
                    re.I,
                ):
                    text, used, lang = mini_text, mini_used, lang
                    block_bindings = mini_bindings
                    mini_ok = True
            if not mini_ok:
                alerts.append(f"block_demoted_to_tails:{rid}")
                demoted_events.extend(evs)
                continue
            block_bindings: list[dict[str, Any]] = mini_bindings if mini_ok else []
        else:
            block_bindings = []
        if len(text) < MIN_BLOCK_CHARS:
            alerts.append(f"block_short:{rid}")
        try:
            from digest_content_quality import (  # noqa: WPS433
                apply_block_paragraph_bindings,
                block_first_paragraph_source_overlap,
                expand_events_used,
            )

            used = expand_events_used(used, evs)
        except ImportError:
            apply_block_paragraph_bindings = None  # type: ignore[misc, assignment]
            block_first_paragraph_source_overlap = None  # type: ignore[misc, assignment]

        block_entry: dict[str, Any] = {
            "id": rid,
            "label": label,
            "digest_text": text,
            "events_used": used,
            "event_count": len(evs),
            "sources_ok": True,
        }
        if block_bindings:
            block_entry["paragraph_bindings"] = block_bindings
        elif apply_block_paragraph_bindings is not None:
            apply_block_paragraph_bindings(block_entry, evs)
        if block_first_paragraph_source_overlap is not None and not block_first_paragraph_source_overlap(
            block_entry
        ):
            block_entry["sources_ok"] = False
        para_n = len([p for p in text.split("\n\n") if p.strip()])
        bindings_n = len(block_entry.get("paragraph_bindings") or [])
        if (
            os.environ.get("DIGEST_SOURCES_STRICT", "1").strip().lower() in ("1", "true", "yes", "on")
            and para_n >= 1
            and bindings_n < para_n
        ):
            block_entry["sources_ok"] = False
        blocks_out.append(apply_language_fields(block_entry, text))

    intro_text, intro_used, intro_lang = _assemble_intro_overture(
        approved,
        blocks_out,
        mode=digest_mode,
        draft=draft,
    )
    intro_text = intro_text[:MAX_INTRO_CHARS]
    if not intro_lang.get("language_ok") or not intro_text.strip():
        alerts.append("intro_language_rejected")
        intro_text, intro_used = _build_intro_fallback(approved, blocks_out)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        intro_lang = language_quality_report(intro_text)
        if not intro_lang.get("language_ok"):
            intro_text = ""
            intro_used = []

    tails_block: dict[str, Any] | None = None
    from digest_region_classifier import TAILS_BLOCK_LABEL  # noqa: WPS433

    used_ids: set[str] = set()
    for block in blocks_out:
        for nid in block.get("events_used") or []:
            if nid:
                used_ids.add(str(nid))
    for nid in intro_used:
        used_ids.add(str(nid))
    from digest_content_quality import keep_min_significance_for_block  # noqa: WPS433

    unused_approved = _unused_approved_events(approved, used_ids)
    sig_floor = keep_min_significance_for_block()
    high_sig_unused = [
        ev
        for ev in unused_approved
        if int(ev.get("significance_1_10", 0) or 0) >= sig_floor
    ]
    other_unused = [ev for ev in unused_approved if ev not in high_sig_unused]
    tail_pool = list(high_sig_unused)
    tail_pool.extend(filter_events_for_block(other_unused, "other_world", mode=digest_mode))
    if demoted_events:
        tail_pool.extend(filter_events_for_block(demoted_events, "tails", mode=digest_mode))
    tail_pool = filter_events_for_block(tail_pool, "tails", mode=digest_mode)
    try:
        from digest_content_quality import filter_stale_tail_events  # noqa: WPS433

        tail_pool = filter_stale_tail_events(tail_pool)
    except ImportError:
        pass
    tails_min_events = _tails_min_block_events()
    if len(tail_pool) >= tails_min_events:
        try:
            t_text, t_used, t_lang = _assemble_tails_block(tail_pool, mode=digest_mode)
            if t_lang.get("language_ok") and t_text.strip():
                from digest_content_quality import polish_block_prose  # noqa: WPS433

                t_text = polish_block_prose(
                    t_text,
                    "tails",
                    tail_pool,
                    next_block_label="ЗАКЛЮЧЕНИЕ",
                )
                tails_block = apply_language_fields(
                    {
                        "id": "tails",
                        "label": TAILS_BLOCK_LABEL,
                        "digest_text": t_text,
                        "events_used": t_used,
                        "event_count": len(tail_pool),
                    },
                    t_text,
                )
            else:
                alerts.append("tails_language_rejected")
        except Exception as exc:
            logger.exception("tails block assembly failed")
            alerts.append(f"tails_failed:{exc}")
    elif tail_pool:
        alerts.append("tails_skipped_short")
    elif high_sig_unused:
        alerts.append("tails_high_sig_unused_not_published")

    if blocks_out and not tails_block:
        last = blocks_out[-1]
        from digest_content_quality import polish_block_prose  # noqa: WPS433

        last_rid = str(last.get("id") or "")
        last_evs = [
            ev
            for ev in approved
            if str(ev.get("news_id") or "") in {str(x) for x in last.get("events_used") or []}
        ]
        last_text = polish_block_prose(
            str(last.get("digest_text") or ""),
            last_rid,
            last_evs or approved[:5],
            next_block_label="ЗАКЛЮЧЕНИЕ",
        )
        last["digest_text"] = last_text

    all_for_conclusion = blocks_out + ([tails_block] if tails_block else [])
    conclusion_text, conclusion_used, con_lang = _assemble_rf_conclusion(
        approved,
        mode=digest_mode,
        draft=draft,
        block_summaries=all_for_conclusion,
    )
    conclusion_text = conclusion_text[:MAX_CONCLUSION_CHARS]
    from digest_rf_conclusion_guard import validate_rf_conclusion  # noqa: WPS433

    rf_ok, conclusion_text, rf_alerts = validate_rf_conclusion(conclusion_text, all_for_conclusion)
    if rf_alerts:
        alerts.extend(rf_alerts)
    if not rf_ok:
        conclusion_text = _rf_conclusion_template_fallback(all_for_conclusion)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        con_lang = language_quality_report(conclusion_text)
        alerts.append("rf_conclusion_semantic_fallback")
    elif conclusion_text and _conclusion_duplicates_blocks(conclusion_text, all_for_conclusion):
        alerts.append("conclusion_block_paste_rejected")
        conclusion_text = _rf_conclusion_template_fallback(all_for_conclusion)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        con_lang = language_quality_report(conclusion_text)
    if not con_lang.get("language_ok") or _conclusion_duplicates_blocks(conclusion_text, all_for_conclusion):
        alerts.append("conclusion_language_rejected")
        conclusion_text = _rf_conclusion_template_fallback(all_for_conclusion)
        from digest_language_guard import language_quality_report  # noqa: WPS433

        con_lang = language_quality_report(conclusion_text)
        if conclusion_text.strip():
            alerts.append("rf_conclusion_template_used")
        else:
            con_lang = {"language_ok": False, "language_alerts": ["rf_conclusion_skipped"]}

    status = "ok" if blocks_out else "error"
    if status == "ok" and alerts:
        status = "degraded"

    from digest_content_quality import (  # noqa: WPS433
        format_digest_publication_header,
        polish_intro_overture,
    )

    intro_text = polish_intro_overture(intro_text)
    intro_text = normalize_publication_lexicon(intro_text)
    for block in blocks_out:
        if isinstance(block, dict) and block.get("digest_text"):
            block["digest_text"] = normalize_publication_lexicon(str(block["digest_text"]))
    if tails_block and isinstance(tails_block, dict) and tails_block.get("digest_text"):
        tails_block["digest_text"] = normalize_publication_lexicon(str(tails_block["digest_text"]))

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
        "header": format_digest_publication_header(as_of_utc=_utc_now_iso()),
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
            "blocks_published": len(blocks_out),
            "assemble_block_ids": assemble_ids,
        },
        "alerts": alerts,
        "quality_flag": _compute_quality_flag(status, alerts, blocks_out, intro_text),
    }
    rag_only = [a for a in alerts if any(x in a for x in ("low_gold", "matches_bad", "gold_similarity"))]
    if rag_only:
        payload["rag_alerts"] = rag_only
    payload = dedupe_blocks_payload(payload)
    payload = finalize_blocks_payload(payload, approved)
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
