#!/usr/bin/env python3
"""LLM post-edit on region blocks: optional critic→editor pilot + deterministic polish."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SCRIPTS_DIR.parent / "runtime"
BLOCKS_IN = RUNTIME_DIR / "digest_blocks_latest.json"
BLOCKS_OUT = RUNTIME_DIR / "digest_blocks_latest.json"
DEBUG_OUT = RUNTIME_DIR / "digest_blocks_editorial_debug_latest.json"

logger = logging.getLogger(__name__)


def _truthy(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _editorial_checklist() -> str:
    from editorial_chain import _digest_editorial_checklist  # noqa: WPS433

    return (
        _digest_editorial_checklist()
        + " Блок региональной сводки: без индексов [N], без ИСТОЧНИКИ, без списков-маркеров. "
        "Удали префиксы «по данным мониторинга; требует верификации», мета-списки LLM "
        "и «Заключение по интересам РФ» внутри регионального блока. "
        "Сохранить факты и атрибуцию; убрать канцелярит и английские вставки. "
        "Проверь согласование рода (посол прокомментировал, не прокомментировала). "
        "Переведи непереведённые английские фразы (MoU, unarmed, Chargé d'Affaires). "
        "Убери самопиар канала и сырые метаданные (status id, номера постов). "
        "Текст лаконичный, логичный, без шаблонов «имеет значение для понимания»."
    )


def _pilot_region_ids() -> set[str]:
    raw = os.environ.get(
        "DIGEST_BLOCKS_EDITORIAL_CRITIC_REGIONS",
        "ukraine_line,middle_east",
    ).strip()
    return {x.strip() for x in raw.split(",") if x.strip()}


def _min_chars_for_llm(block: dict[str, Any] | None = None) -> int:
    """Минимальная длина блока для LLM-editorial; для russia_internal — отдельный порог."""
    rid = _block_region_id(block) if isinstance(block, dict) else ""
    if rid == "russia_internal":
        try:
            return int(os.environ.get("DIGEST_BLOCKS_EDITORIAL_MIN_CHARS_RUSSIA_INTERNAL", "150"))
        except ValueError:
            return 150
    try:
        return int(os.environ.get("DIGEST_BLOCKS_EDITORIAL_MIN_CHARS", "400"))
    except ValueError:
        return 400


def _block_region_id(block: dict[str, Any]) -> str:
    return str(block.get("id") or "").strip()


def _two_stage_enabled_for_block(block: dict[str, Any]) -> bool:
    if not _truthy("DIGEST_BLOCKS_EDITORIAL_CRITIC", "1"):
        return False
    rid = _block_region_id(block)
    if not rid:
        return False
    if _truthy("DIGEST_BLOCKS_EDITORIAL_CRITIC_ALL_REGIONS", "0"):
        return True
    pilot = _pilot_region_ids()
    return rid in pilot if pilot else False


def _style_examples_for_block(block: dict[str, Any]) -> str:
    try:
        from digest_style_examples import format_style_examples_for_prompt  # noqa: WPS433
    except ImportError:
        return ""
    region_id = _block_region_id(block) or "global"
    theses = [str(block.get("digest_text") or "")]
    events_used = block.get("events_used")
    if isinstance(events_used, list):
        for eid in events_used[:8]:
            theses.append(str(eid))
    return format_style_examples_for_prompt(region_id, theses)


def _deterministic_polish(text: str, label: str, region_id: str = "") -> str:
    from digest_content_quality import (  # noqa: WPS433
        dedupe_block_heading,
        normalize_publication_lexicon,
        polish_block_prose,
        strip_verification_boilerplate,
    )

    try:
        from digest_prose_sanitizer import sanitize_prose  # noqa: WPS433

        text = sanitize_prose(text or "")
    except ImportError:
        pass
    rid = region_id or label
    t = strip_verification_boilerplate(text)
    t = polish_block_prose(t, rid, [{"thesis": t, "significance_1_10": 10}], block_label=label)
    return dedupe_block_heading(normalize_publication_lexicon(t), label)


def _load_block_prompt(name: str, **variables: str) -> str:
    from digest_prompt_loader import load_block_prompt  # noqa: WPS433

    return load_block_prompt(name, **variables)


def _delegate(profile: str, goal: str, context: str) -> dict[str, Any]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import _run_digest_profile_delegate  # noqa: WPS433

    return _run_digest_profile_delegate(
        profile,
        {"goal": goal, "context": context, "toolsets": ["file"]},
    )


def _payload_from_delegate(asm: dict[str, Any]) -> dict[str, Any]:
    payload = asm.get("payload")
    return payload if isinstance(payload, dict) else {}


def _critic_block(profile: str, label: str, region_id: str, text: str, *, style_block: str = "") -> dict[str, Any]:
    checklist = _editorial_checklist()
    goal = _load_block_prompt(
        "region_critic",
        label=label,
        region_id=region_id,
        editorial_checklist=checklist,
    )
    style_section = f"\n\nПримеры подачи (стиль):\n{style_block}\n" if style_block else ""
    ctx = f"Блок: {label}\n{style_section}\nТекст:\n{text[:9500]}\n"
    asm = _delegate(profile, goal, ctx)
    payload = _payload_from_delegate(asm)
    issues = payload.get("issues")
    if not isinstance(issues, list):
        issues = []
    approved = bool(payload.get("approved", not issues))
    return {
        "approved": approved,
        "issues": issues,
        "delegate_status": asm.get("delegate_status"),
        "summary_tail": (asm.get("summary_tail") or "")[-500:],
    }


def _editor_block(
    profile: str,
    label: str,
    region_id: str,
    text: str,
    critic: dict[str, Any],
    *,
    style_block: str = "",
) -> tuple[str, dict[str, Any]]:
    from digest_language_guard import language_quality_report  # noqa: WPS433

    issues_json = json.dumps(critic.get("issues") or [], ensure_ascii=False)[:6000]
    goal = _load_block_prompt(
        "region_editor",
        label=label,
        region_id=region_id,
        editorial_checklist=_editorial_checklist(),
        critic_issues_json=issues_json,
        source_text=text[:9000],
    )
    style_section = f"\n\nПримеры подачи (стиль):\n{style_block}\n" if style_block else ""
    ctx = f"Блок: {label} (id={region_id})\n{style_section}\n"
    asm = _delegate(profile, goal, ctx)
    payload = _payload_from_delegate(asm)
    out = str(payload.get("digest_text") or text).strip()
    rep = language_quality_report(out)
    meta = {"delegate_status": asm.get("delegate_status"), "language": rep, "mode": "critic_editor"}
    return out, meta


def _edit_block_single_stage(profile: str, label: str, text: str) -> tuple[str, dict[str, Any]]:
    from digest_language_guard import language_quality_report  # noqa: WPS433

    goal = (
        f"Ты digestEditorAgent. Отредактируй текст блока «{label}» военно-политической сводки. "
        f"{_editorial_checklist()} "
        'Верни JSON: {"payload":{"digest_text":"..."}}'
    )
    ctx = f"Блок: {label}\n\nТекст:\n{text[:9500]}\n"
    asm = _delegate(profile, goal, ctx)
    payload = _payload_from_delegate(asm)
    out = str(payload.get("digest_text") or text).strip()
    rep = language_quality_report(out)
    return out, {"delegate_status": asm.get("delegate_status"), "language": rep, "mode": "single_stage"}


def _edit_region_block(
    block: dict[str, Any],
    *,
    editor_profile: str,
    critic_profile: str,
) -> dict[str, Any]:
    label = str(block.get("label") or block.get("id") or "")
    region_id = _block_region_id(block)
    before = str(block.get("digest_text") or "").strip()
    stage_log: dict[str, Any] = {
        "block": label,
        "region_id": region_id,
        "mode": "deterministic_only",
        "chars_before": len(before),
        "preview_before": before[:400],
    }
    if len(before) < _min_chars_for_llm(block):
        block["digest_text"] = _deterministic_polish(before, label, region_id)
        stage_log["chars_after"] = len(block["digest_text"])
        stage_log["skipped_llm"] = "below_min_chars"
        return stage_log

    try:
        style_block = _style_examples_for_block(block)
        if _two_stage_enabled_for_block(block):
            critic = _critic_block(critic_profile, label, region_id, before, style_block=style_block)
            stage_log["critic"] = critic
            edited, meta = _editor_block(
                editor_profile,
                label,
                region_id,
                before,
                critic,
                style_block=style_block,
            )
            stage_log["mode"] = meta.get("mode", "critic_editor")
            stage_log.update(meta)
            if str(meta.get("delegate_status") or "").lower() == "failed":
                edited = before
                stage_log["fallback"] = "deterministic_after_failed"
        else:
            edited, meta = _edit_block_single_stage(editor_profile, label, before)
            stage_log["mode"] = meta.get("mode", "single_stage")
            stage_log.update(meta)
        if str(stage_log.get("delegate_status") or "").lower() == "failed":
            edited = before
            stage_log["fallback"] = "deterministic_after_failed"
        block["digest_text"] = _deterministic_polish(edited, label, region_id)
        block["editorial_meta"] = {
            k: stage_log.get(k)
            for k in ("mode", "delegate_status", "language", "critic", "fallback")
            if stage_log.get(k) is not None
        }
    except Exception as exc:
        logger.exception("block editorial failed %s", label)
        block["digest_text"] = _deterministic_polish(before, label, region_id)
        stage_log["error"] = str(exc)[:200]
        stage_log["fallback"] = "deterministic_polish"

    stage_log["chars_after"] = len(str(block.get("digest_text") or ""))
    stage_log["preview_after"] = str(block.get("digest_text") or "")[:400]
    return stage_log


def run_blocks_editorial() -> dict[str, Any]:
    if not _truthy("DIGEST_BLOCKS_EDITORIAL", "1"):
        return {"status": "skipped", "reason": "DIGEST_BLOCKS_EDITORIAL disabled"}
    if not BLOCKS_IN.is_file():
        return {"status": "error", "reason": "missing digest_blocks_latest.json"}

    data = json.loads(BLOCKS_IN.read_text(encoding="utf-8"))
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return {"status": "skipped", "reason": f"blocks status={data.get('status')}"}

    editor_profile = os.environ.get("DIGEST_BLOCKS_EDITORIAL_PROFILE", "digesteditor").strip() or "digesteditor"
    critic_profile = (
        os.environ.get("DIGEST_BLOCKS_EDITORIAL_CRITIC_PROFILE", "infovalidator").strip() or "infovalidator"
    )
    stages: list[dict[str, Any]] = []
    blocks = data.get("blocks") or []
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            if not str(block.get("digest_text") or "").strip():
                continue
            stages.append(
                _edit_region_block(
                    block,
                    editor_profile=editor_profile,
                    critic_profile=critic_profile,
                )
            )

    intro = data.get("intro_overture")
    if isinstance(intro, dict) and str(intro.get("digest_text") or "").strip():
        intro_raw = str(intro.get("digest_text") or "")
        fake = {"id": "intro", "label": "Запевка", "digest_text": intro_raw}
        stages.append(_edit_region_block(fake, editor_profile=editor_profile, critic_profile=critic_profile))
        intro["digest_text"] = fake.get("digest_text", intro_raw)
        if fake.get("editorial_meta"):
            intro["editorial_meta"] = fake["editorial_meta"]

    rf = data.get("rf_conclusion")
    if isinstance(rf, dict) and str(rf.get("digest_text") or "").strip():
        rf_raw = str(rf.get("digest_text") or "")
        fake = {"id": "rf_conclusion", "label": "Заключение", "digest_text": rf_raw}
        stages.append(_edit_region_block(fake, editor_profile=editor_profile, critic_profile=critic_profile))
        rf["digest_text"] = fake.get("digest_text", rf_raw)
        if fake.get("editorial_meta"):
            rf["editorial_meta"] = fake["editorial_meta"]

    from digest_content_quality import finalize_blocks_payload  # noqa: WPS433

    data = finalize_blocks_payload(data)

    data["editorial_pass_at_utc"] = _utc_now()
    BLOCKS_OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "status": "ok",
        "stages": stages,
        "generated_at_utc": _utc_now(),
        "critic_pilot_regions": sorted(_pilot_region_ids()),
        "two_stage_critic": _truthy("DIGEST_BLOCKS_EDITORIAL_CRITIC", "1"),
    }
    DEBUG_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    summary = run_blocks_editorial()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("status") in ("ok", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
