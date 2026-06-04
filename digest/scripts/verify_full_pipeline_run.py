#!/usr/bin/env python3
"""Post-run acceptance checks for a full digest pipeline execution."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SCRIPTS_DIR.parent / "runtime"

BLOCKS_FILE = RUNTIME_DIR / "digest_blocks_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
EVIDENCE_FILE = RUNTIME_DIR / "evidence_table_latest.json"
DIAG_FILE = RUNTIME_DIR / "pipeline_diagnostics_latest.json"

_INCIDENT_PATTERNS = [
    (re.compile(r"Search\s+Menu", re.I), "RT navigation chrome"),
    (re.compile(r"Канал\s+RT\s+на\s+Telegram", re.I), "RT Telegram promo"),
    (re.compile(r"Ключевое\s+за\s+\d{1,2}\s+(?:январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)", re.I), "TG digest header"),
    (re.compile(r"(?:^|\n\n)\s*Она\s+написала\s*:", re.I | re.M), "orphan pronoun lead"),
]


def _parse_ts(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _check_freshness(path: Path, field: str, since_minutes: int) -> list[str]:
    errors: list[str] = []
    doc = _load_json(path)
    ts = _parse_ts(str(doc.get(field) or doc.get("generated_at_utc") or ""))
    if not ts:
        errors.append(f"missing_timestamp:{path.name}")
        return errors
    if datetime.now(timezone.utc) - ts > timedelta(minutes=since_minutes):
        errors.append(f"stale_artifact:{path.name}:{field}")
    return errors


def _scan_prose(text: str, *, context: str) -> list[str]:
    hits: list[str] = []
    for pat, label in _INCIDENT_PATTERNS:
        if pat.search(text or ""):
            hits.append(f"incident_pattern:{context}:{label}")
    return hits


def verify(*, since_minutes: int = 180, mode: str = "daily") -> tuple[bool, list[str]]:
    errors: list[str] = []
    errors.extend(_check_freshness(EVIDENCE_FILE, "generated_at_utc", since_minutes))
    errors.extend(_check_freshness(ASSESSMENTS_FILE, "generated_at_utc", since_minutes))
    errors.extend(_check_freshness(BLOCKS_FILE, "generated_at_utc", since_minutes))

    diag = _load_json(DIAG_FILE)
    done = int(diag.get("events_done", 0) or 0)
    if done <= 0:
        errors.append("orchestrator_events_done_zero")
    for alert in diag.get("alerts") or []:
        if "merge_skipped" in str(alert):
            errors.append(f"orchestrator_alert:{alert}")

    assessments = _load_json(ASSESSMENTS_FILE)
    items = assessments.get("news_assessments") or []
    if not isinstance(items, list) or not items:
        errors.append("empty_news_assessments")

    blocks_doc = _load_json(BLOCKS_FILE)
    if str(blocks_doc.get("status") or "").lower() not in ("ok", "degraded"):
        errors.append(f"blocks_status:{blocks_doc.get('status')}")

    for block in blocks_doc.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "block")
        text = str(block.get("digest_text") or "")
        errors.extend(_scan_prose(text, context=rid))

    tails = blocks_doc.get("tails_block")
    if isinstance(tails, dict):
        errors.extend(_scan_prose(str(tails.get("digest_text") or ""), context="tails"))

    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from digest_publish_gate import validate_blocks_payload  # noqa: WPS433

        ok, gate_errors = validate_blocks_payload(blocks_doc)
        if not ok:
            errors.extend([f"publish_gate:{e}" for e in gate_errors])
    except ImportError as exc:
        errors.append(f"publish_gate_import:{exc}")

    intro = blocks_doc.get("intro_overture")
    if isinstance(intro, dict):
        errors.extend(_scan_prose(str(intro.get("digest_text") or ""), context="intro"))

    ukr = next(
        (b for b in (blocks_doc.get("blocks") or []) if isinstance(b, dict) and b.get("id") in ("ukraine_line", "ukraine")),
        None,
    )
    if isinstance(ukr, dict):
        paras = [p.strip() for p in str(ukr.get("digest_text") or "").split("\n\n") if p.strip()]
        used = ukr.get("events_used") or []
        if len(paras) >= 2 and len(used) < 2:
            errors.append("ukraine_insufficient_events_used_for_paragraphs")

    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from digest_publish_format import (  # noqa: WPS433
            load_assessment_rows,
            resolve_source_rows_for_order,
            sources_strict_enabled,
            validate_block_sources_relevance,
        )
        from digest_content_quality import block_first_paragraph_source_overlap  # noqa: WPS433

        root = SCRIPTS_DIR.parent.parent
        rows = load_assessment_rows(root)
        for block in blocks_doc.get("blocks") or []:
            if not isinstance(block, dict):
                continue
            rid = str(block.get("id") or "block")
            text = str(block.get("digest_text") or "")
            if block.get("sources_ok") is False:
                errors.append(f"source_body_mismatch:{rid}")
            elif not block_first_paragraph_source_overlap(block):
                errors.append(f"source_body_mismatch:{rid}")
            bindings = block.get("paragraph_bindings")
            order = block.get("events_used") or []
            if sources_strict_enabled() and isinstance(order, list) and order:
                resolved = resolve_source_rows_for_order([str(x) for x in order], rows, hermes_home=root)
                if len(resolved) < len([p for p in text.split("\n\n") if p.strip()]):
                    errors.append(f"sources_unresolved:{rid}")
                ok_src, _ = validate_block_sources_relevance(text, resolved)
                if not ok_src and text.strip():
                    errors.append(f"block_sources_mismatch:{rid}")
            if isinstance(bindings, list):
                for row in bindings:
                    if not isinstance(row, dict):
                        continue
                    thesis = str(row.get("thesis") or "")
                    url = str(row.get("source_url") or "")
                    if "japantimes" in url.lower() and re.search(
                        r"папа|понтиф|vatican|pope",
                        thesis,
                        re.I,
                    ) and re.search(r"китай|япон|нато", text, re.I):
                        errors.append("must_fail:japan_times_pope_with_china_japan_body")
    except ImportError as exc:
        errors.append(f"strict_sources_verify_import:{exc}")

    return len(errors) == 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify digest full pipeline artifacts")
    parser.add_argument("--since-minutes", type=int, default=180)
    parser.add_argument("--mode", default="daily")
    args = parser.parse_args()
    ok, errors = verify(since_minutes=args.since_minutes, mode=args.mode)
    print(json.dumps({"ok": ok, "mode": args.mode, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
