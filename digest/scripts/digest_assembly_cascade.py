#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LLM-каскад сборки финального дайджеста: digestAssemblerAgent → editor → critic → analyst.

Читает news_assessments_latest.json и digest_draft_latest.json, пишет digest_assembled_latest.json.
Включение: DIGEST_ASSEMBLY_CASCADE=1 (по умолчанию при DIGEST_PIPELINE_BACKEND=hermes_delegate).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSEMBLED_FILE = RUNTIME_DIR / "digest_assembled_latest.json"
MIN_DIGEST_CHARS = 500

logger = logging.getLogger(__name__)


def _truthy(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def assembly_cascade_enabled() -> bool:
    explicit = os.environ.get("DIGEST_ASSEMBLY_CASCADE", "").strip()
    if explicit:
        return _truthy("DIGEST_ASSEMBLY_CASCADE", "0")
    backend = (os.environ.get("DIGEST_PIPELINE_BACKEND") or "hermes_delegate").strip().lower()
    return backend == "hermes_delegate"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_assessments() -> dict[str, Any]:
    if not ASSESSMENTS_FILE.is_file():
        return {"news_assessments": [], "report_type": "daily"}
    return json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))


def load_draft() -> dict[str, Any]:
    if not DRAFT_FILE.is_file():
        return {}
    try:
        return json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def write_assembled_artifact(
    *,
    status: str,
    digest_text: str,
    stages: dict[str, Any],
    mode: str,
    events_used: list[str],
    thesis: str,
    alerts: list[str] | None = None,
) -> Path:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    out = {
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "digest_mode": mode,
        "digest_text": digest_text,
        "events_used": events_used,
        "thesis": thesis,
        "stages": stages,
        "alerts": alerts or [],
        "pipeline": "digest_assembly_cascade",
    }
    ASSEMBLED_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return ASSEMBLED_FILE


def run_assembly_cascade(mode: str | None = None) -> dict[str, Any]:
    """Запуск каскада; возвращает сводку для stdout/cron."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    from digest_hermes_delegation import filter_approved_assessments, run_digest_full_cascade

    assessments = load_assessments()
    draft = load_draft()
    report_type = str(assessments.get("report_type") or draft.get("report_type") or "daily")
    digest_mode = mode or (
        "weekly" if "weekly" in report_type else os.environ.get("HERMES_DIGEST_MODE", "daily")
    )

    items = assessments.get("news_assessments") or []
    approved = filter_approved_assessments(items if isinstance(items, list) else [])
    if not approved:
        write_assembled_artifact(
            status="error",
            digest_text="",
            stages={},
            mode=digest_mode,
            events_used=[],
            thesis="",
            alerts=["no_approved_assessments"],
        )
        return {"status": "error", "reason": "no_approved_assessments", "approved_count": 0}

    stages_out = run_digest_full_cascade(digest_mode, approved, draft=draft)
    digest_text = str(stages_out.get("digest_text") or "").strip()
    events_used = stages_out.get("events_used") or []
    if not isinstance(events_used, list):
        events_used = []
    thesis = str(stages_out.get("thesis") or "")

    stage_summary = {
        k: {"status": v.get("status"), "profile": v.get("profile")}
        for k, v in stages_out.items()
        if isinstance(v, dict) and k.startswith("digest_")
    }

    if len(digest_text) < MIN_DIGEST_CHARS:
        write_assembled_artifact(
            status="degraded",
            digest_text=digest_text,
            stages=stage_summary,
            mode=digest_mode,
            events_used=[str(x) for x in events_used],
            thesis=thesis,
            alerts=["digest_text_too_short"],
        )
        return {
            "status": "degraded",
            "digest_text_chars": len(digest_text),
            "events_used_count": len(events_used),
            "artifact_path": str(ASSEMBLED_FILE),
        }

    write_assembled_artifact(
        status="ok",
        digest_text=digest_text,
        stages=stage_summary,
        mode=digest_mode,
        events_used=[str(x) for x in events_used],
        thesis=thesis,
    )
    return {
        "status": "ok",
        "digest_text_chars": len(digest_text),
        "events_used_count": len(events_used),
        "artifact_path": str(ASSEMBLED_FILE),
        "stages": stage_summary,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not assembly_cascade_enabled():
        print(
            json.dumps(
                {"status": "skipped", "reason": "DIGEST_ASSEMBLY_CASCADE disabled"},
                ensure_ascii=False,
            )
        )
        return 0
    if not DRAFT_FILE.is_file():
        print(json.dumps({"status": "error", "reason": "missing_digest_draft"}, ensure_ascii=False))
        return 1
    if not ASSESSMENTS_FILE.is_file():
        print(json.dumps({"status": "error", "reason": "missing_news_assessments"}, ensure_ascii=False))
        return 1

    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], default=None)
    args = parser.parse_args()

    try:
        summary = run_assembly_cascade(args.mode)
    except Exception as exc:
        logger.exception("digest_assembly_cascade failed")
        write_assembled_artifact(
            status="error",
            digest_text="",
            stages={},
            mode=args.mode or "daily",
            events_used=[],
            thesis="",
            alerts=[str(exc)],
        )
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1

    block = "\n## DIGEST_ASSEMBLY_CASCADE\n" + json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    print(block, flush=True)
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
