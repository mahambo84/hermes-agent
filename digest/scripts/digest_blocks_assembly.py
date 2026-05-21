#!/usr/bin/env python3
"""Per-region digest assembly (pilot: Ukraine, Middle East, Europe) + RF conclusion."""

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
MAX_CONCLUSION_CHARS = 3000
MIN_BLOCK_CHARS = 80
MIN_BLOCK_EVENTS = 1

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
    raw = os.environ.get("DIGEST_REGION_BLOCKS", "ukraine,middle_east,europe").strip()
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


def _strip_sources_and_cites(text: str) -> str:
    from digest_publish_format import (  # noqa: WPS433
        _strip_existing_sources_block,
        strip_inline_citation_markers,
        strip_meta_preamble,
    )

    t = strip_meta_preamble(text or "")
    t = _strip_existing_sources_block(t)
    return strip_inline_citation_markers(t).strip()


def _assemble_block_text(
    region_id: str,
    label: str,
    events: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
) -> tuple[str, list[str]]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import _run_digest_profile_delegate  # noqa: WPS433

    compact = json.dumps(events[:24], ensure_ascii=False)[:14000]
    goal = (
        f"Ты digestAssemblerAgent. Собери связный русский текст блока «{label}» военно-политической сводки. "
        f"Только события региона {region_id}. Без маркированного списка, без индексов [N], без блока ИСТОЧНИКИ. "
        "На каждый факт: кто, что сделал/произошло, когда (если есть в данных), контекст и значение — "
        "не одно предложение-заглушка («разместил контент в соцсетях» без сути). "
        f"Лимит {MAX_BLOCK_CHARS} символов. "
        'Ответ JSON одной строкой: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    ctx = f"Режим: {mode}\nРегион: {label}\nСобытия JSON:\n{compact}\n"
    asm = _run_digest_profile_delegate(
        "digestassembler",
        {"goal": goal, "context": ctx, "toolsets": ["file"]},
    )
    payload = asm.get("payload") if isinstance(asm.get("payload"), dict) else {}
    text = _strip_sources_and_cites(str(payload.get("digest_text") or ""))
    used = payload.get("events_used") or []
    if not isinstance(used, list) or not used:
        used = [str(e.get("news_id")) for e in events if e.get("news_id")]
    used = [str(x) for x in used if x][:24]
    if len(text) < MIN_BLOCK_CHARS and events:
        parts = []
        for ev in events[:8]:
            th = str(ev.get("thesis") or "").strip()
            if th:
                parts.append(th)
        text = "\n\n".join(parts)[:MAX_BLOCK_CHARS]
        used = [str(e.get("news_id")) for e in events[:8] if e.get("news_id")]
    return text[:MAX_BLOCK_CHARS], used


def _assemble_rf_conclusion(
    all_events: list[dict[str, Any]],
    *,
    mode: str,
    draft: dict[str, Any],
    block_summaries: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import _run_digest_profile_delegate  # noqa: WPS433

    ranked = sorted(
        all_events,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )[:20]
    compact = json.dumps(ranked, ensure_ascii=False)[:12000]
    hints = json.dumps(
        [{"region": b.get("label"), "chars": len(str(b.get("digest_text") or ""))} for b in block_summaries],
        ensure_ascii=False,
    )[:2000]
    goal = (
        "Ты digestEditorAgent. Напиши заключительный блок ЗАКЛЮЧЕНИЕ для интересов Российской Федерации. "
        "Сначала 3–5 конкретных нитей данного выпуска (регионы, акторы, риски), затем связка с интересами РФ. "
        "Без индексов [N], без ИСТОЧНИКИ, без шапки ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА. "
        f"Лимит {MAX_CONCLUSION_CHARS} символов. "
        'Ответ JSON: {"payload":{"digest_text":"...","events_used":["news_id",...]}}'
    )
    ctx = f"Режим: {mode}\nКратко по блокам: {hints}\nСобытия JSON:\n{compact}\n"
    ed = _run_digest_profile_delegate(
        "digesteditor",
        {"goal": goal, "context": ctx, "toolsets": ["file"]},
    )
    payload = ed.get("payload") if isinstance(ed.get("payload"), dict) else {}
    text = _strip_sources_and_cites(str(payload.get("digest_text") or ""))
    used = payload.get("events_used") or []
    if not isinstance(used, list):
        used = []
    used = [str(x) for x in used if x][:15]
    if not used:
        used = [str(e.get("news_id")) for e in ranked[:10] if e.get("news_id")]
    if not text.strip():
        text = str(draft.get("rf_conclusion") or draft.get("main_thesis") or "").strip()[:MAX_CONCLUSION_CHARS]
    return text[:MAX_CONCLUSION_CHARS], used


def write_blocks_artifact(payload: dict[str, Any]) -> Path:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    BLOCKS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return BLOCKS_FILE


def run_blocks_assembly(mode: str | None = None) -> dict[str, Any]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import filter_approved_assessments  # noqa: WPS433
    from digest_region_classifier import (  # noqa: WPS433
        PILOT_REGION_ORDER,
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
    id_to_label = {rid: lbl for rid, lbl in PILOT_REGION_ORDER}

    blocks_out: list[dict[str, Any]] = []
    alerts: list[str] = []

    for rid in region_ids:
        label = id_to_label.get(rid, rid)
        evs = groups.get(rid) or []
        if len(evs) < MIN_BLOCK_EVENTS:
            alerts.append(f"block_skipped_empty:{rid}")
            continue
        try:
            text, used = _assemble_block_text(rid, label, evs, mode=digest_mode, draft=draft)
        except Exception as exc:
            logger.exception("block assembly failed %s", rid)
            alerts.append(f"block_failed:{rid}:{exc}")
            continue
        if len(text) < MIN_BLOCK_CHARS:
            alerts.append(f"block_short:{rid}")
        blocks_out.append(
            {
                "id": rid,
                "label": label,
                "digest_text": text,
                "events_used": used,
                "event_count": len(evs),
            }
        )

    other_count = len(groups.get(_OTHER_ID) or [])
    conclusion_text, conclusion_used = _assemble_rf_conclusion(
        approved,
        mode=digest_mode,
        draft=draft,
        block_summaries=blocks_out,
    )

    status = "ok" if blocks_out else "error"
    if status == "ok" and alerts:
        status = "degraded"

    payload: dict[str, Any] = {
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "digest_mode": digest_mode,
        "pipeline": "digest_blocks_assembly",
        "header": {
            "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
            "date_msk": _msk_date_line(),
        },
        "blocks": blocks_out,
        "rf_conclusion": {
            "digest_text": conclusion_text,
            "events_used": conclusion_used,
        },
        "stats": {
            "approved_count": len(approved),
            "other_region_count": other_count,
            "blocks_published": len(blocks_out),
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
