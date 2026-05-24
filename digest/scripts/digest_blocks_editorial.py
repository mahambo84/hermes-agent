#!/usr/bin/env python3
"""LLM terminology+style pass on each region block before publish."""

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
        "Сохранить факты и атрибуцию; убрать канцелярит и английские вставки."
    )


def _deterministic_polish(text: str, label: str) -> str:
    from digest_content_quality import (  # noqa: WPS433
        dedupe_block_heading,
        normalize_publication_lexicon,
        polish_block_prose,
        strip_verification_boilerplate,
    )

    t = strip_verification_boilerplate(text)
    t = polish_block_prose(t, label, [{"thesis": t, "significance_1_10": 10}])
    return dedupe_block_heading(normalize_publication_lexicon(t), label)


def _edit_block(profile: str, label: str, text: str) -> tuple[str, dict[str, Any]]:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import _run_digest_profile_delegate  # noqa: WPS433
    from digest_language_guard import language_quality_report  # noqa: WPS433

    goal = (
        f"Ты digestEditorAgent. Отредактируй текст блока «{label}» военно-политической сводки. "
        f"{_editorial_checklist()} "
        "Верни JSON: {\"payload\":{\"digest_text\":\"...\"}}"
    )
    ctx = f"Блок: {label}\n\nТекст:\n{text[:9500]}\n"
    asm = _run_digest_profile_delegate(profile, {"goal": goal, "context": ctx, "toolsets": ["file"]})
    payload = asm.get("payload") if isinstance(asm.get("payload"), dict) else {}
    out = str(payload.get("digest_text") or text).strip()
    rep = language_quality_report(out)
    return out, {"delegate_status": asm.get("delegate_status"), "language": rep}


def run_blocks_editorial() -> dict[str, Any]:
    if not _truthy("DIGEST_BLOCKS_EDITORIAL", "1"):
        return {"status": "skipped", "reason": "DIGEST_BLOCKS_EDITORIAL disabled"}
    if not BLOCKS_IN.is_file():
        return {"status": "error", "reason": "missing digest_blocks_latest.json"}

    data = json.loads(BLOCKS_IN.read_text(encoding="utf-8"))
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return {"status": "skipped", "reason": f"blocks status={data.get('status')}"}

    profile = os.environ.get("DIGEST_BLOCKS_EDITORIAL_PROFILE", "digesteditor").strip() or "digesteditor"
    stages: list[dict[str, Any]] = []
    blocks = data.get("blocks") or []
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            label = str(block.get("label") or block.get("id") or "")
            text = str(block.get("digest_text") or "").strip()
            if len(text) < 80:
                continue
            try:
                edited, meta = _edit_block(profile, label, text)
                block["digest_text"] = _deterministic_polish(edited, label)
                block["editorial_meta"] = meta
                stages.append({"block": label, "chars": len(block["digest_text"]), **meta})
            except Exception as exc:
                logger.exception("block editorial failed %s", label)
                block["digest_text"] = _deterministic_polish(text, label)
                stages.append({"block": label, "error": str(exc)[:200], "fallback": "deterministic_polish"})

    intro = data.get("intro_overture")
    if isinstance(intro, dict) and str(intro.get("digest_text") or "").strip():
        intro_raw = str(intro.get("digest_text") or "")
        try:
            edited, meta = _edit_block(profile, "Запевка", intro_raw)
            intro["digest_text"] = _deterministic_polish(edited, "Запевка")
            stages.append({"block": "intro", "chars": len(intro["digest_text"]), **meta})
        except Exception as exc:
            intro["digest_text"] = _deterministic_polish(intro_raw, "Запевка")
            stages.append({"block": "intro", "error": str(exc)[:200], "fallback": "deterministic_polish"})

    rf = data.get("rf_conclusion")
    if isinstance(rf, dict) and str(rf.get("digest_text") or "").strip():
        rf_raw = str(rf.get("digest_text") or "")
        try:
            edited, meta = _edit_block(profile, "Заключение", rf_raw)
            rf["digest_text"] = _deterministic_polish(edited, "Заключение")
            stages.append({"block": "rf_conclusion", "chars": len(rf["digest_text"]), **meta})
        except Exception as exc:
            rf["digest_text"] = _deterministic_polish(rf_raw, "Заключение")
            stages.append({"block": "rf_conclusion", "error": str(exc)[:200], "fallback": "deterministic_polish"})

    from digest_content_quality import finalize_blocks_payload  # noqa: WPS433

    data = finalize_blocks_payload(data)

    data["editorial_pass_at_utc"] = _utc_now()
    BLOCKS_OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"status": "ok", "stages": stages, "generated_at_utc": _utc_now()}
    DEBUG_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    summary = run_blocks_editorial()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("status") in ("ok", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
