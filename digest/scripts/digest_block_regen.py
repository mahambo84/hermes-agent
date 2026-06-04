#!/usr/bin/env python3
"""Regenerate failing digest blocks via critic→editor loop before publication."""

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
BLOCKS_PATH = RUNTIME_DIR / "digest_blocks_latest.json"
DEBUG_PATH = RUNTIME_DIR / "digest_block_regen_debug_latest.json"

logger = logging.getLogger(__name__)


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _regen_max() -> int:
    try:
        return max(0, int(os.environ.get("DIGEST_BLOCK_REGEN_MAX", "2")))
    except ValueError:
        return 2


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_SOURCE_SOFT_PREFIXES = (
    "block_no_sources",
    "block_sources_mismatch",
    "sources_low_coverage",
    "source_irrelevant",
)


def _regenerate_block(block: dict[str, Any]) -> dict[str, Any]:
    from digest_blocks_editorial import (  # noqa: WPS433
        _edit_region_block,
        _deterministic_polish,
        _block_region_id,
    )

    editor_profile = os.environ.get("DIGEST_BLOCKS_EDITORIAL_PROFILE", "digesteditor").strip() or "digesteditor"
    critic_profile = (
        os.environ.get("DIGEST_BLOCKS_EDITORIAL_CRITIC_PROFILE", "infovalidator").strip() or "infovalidator"
    )
    label = str(block.get("label") or block.get("id") or "")
    region_id = _block_region_id(block)
    before = str(block.get("digest_text") or "")
    stage = _edit_region_block(
        block,
        editor_profile=editor_profile,
        critic_profile=critic_profile,
    )
    return {
        "region_id": region_id,
        "label": label,
        "chars_before": len(before),
        "chars_after": len(str(block.get("digest_text") or "")),
        "stage": stage,
    }


def _regenerate_rf_conclusion(payload: dict[str, Any]) -> dict[str, Any]:
    from digest_blocks_assembly import (  # noqa: WPS433
        _assemble_rf_conclusion,
        blocks_assembly_mode,
        load_assessments,
    )
    from digest_hermes_delegation import filter_approved_assessments  # noqa: WPS433

    blocks = [b for b in payload.get("blocks") or [] if isinstance(b, dict)]
    approved = filter_approved_assessments(load_assessments().get("news_assessments") or [])
    mode = blocks_assembly_mode()
    before = str((payload.get("rf_conclusion") or {}).get("digest_text") or "")
    text, _used, lang = _assemble_rf_conclusion(
        approved,
        mode=mode,
        draft={},
        block_summaries=blocks,
    )
    stage: dict[str, Any] = {"mode": "rf_llm_regen", "language_ok": bool(lang.get("language_ok"))}
    if lang.get("language_ok") and text.strip():
        payload["rf_conclusion"] = {
            "digest_text": text,
            "events_used": [],
            "regen_source": "llm",
        }
        stage["chars_after"] = len(text)
    else:
        stage["chars_after"] = len(before)
        stage["skipped"] = "language_or_empty"
    return {
        "region_id": "rf_conclusion",
        "label": "ЗАКЛЮЧЕНИЕ",
        "chars_before": len(before),
        "chars_after": len(str((payload.get("rf_conclusion") or {}).get("digest_text") or "")),
        "stage": stage,
    }


def _block_alerts_for_rid(final_report: dict[str, Any], rid: str) -> list[str]:
    br = (final_report.get("block_results") or {}).get(rid) or {}
    return [str(a) for a in (br.get("alerts") or [])]


def _failing_only_soft(rid: str, final_report: dict[str, Any]) -> bool:
    if rid == "rf_conclusion":
        return False
    block_alerts = _block_alerts_for_rid(final_report, rid)
    if not block_alerts:
        return False
    return all(
        a.startswith("critic_rejected:")
        or any(a.startswith(prefix) for prefix in _SOURCE_SOFT_PREFIXES)
        for a in block_alerts
    )


def _has_source_soft_alerts(final_report: dict[str, Any], rid: str) -> bool:
    alerts = _block_alerts_for_rid(final_report, rid)
    return any(any(a.startswith(prefix) for prefix in _SOURCE_SOFT_PREFIXES) for a in alerts)


def run_block_regen(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if not _truthy("DIGEST_BLOCK_REGEN", "1"):
        return {"status": "skipped", "reason": "DIGEST_BLOCK_REGEN disabled"}

    max_rounds = _regen_max()
    if max_rounds <= 0:
        return {"status": "skipped", "reason": "DIGEST_BLOCK_REGEN_MAX=0"}

    if payload is None:
        if not BLOCKS_PATH.is_file():
            return {"status": "error", "reason": "missing digest_blocks_latest.json"}
        payload = json.loads(BLOCKS_PATH.read_text(encoding="utf-8"))

    from digest_pre_publish_check import check_blocks_payload  # noqa: WPS433
    from digest_content_quality import finalize_blocks_payload  # noqa: WPS433

    rounds_log: list[dict[str, Any]] = []
    suppressed: list[str] = []

    for round_idx in range(max_rounds):
        report = check_blocks_payload(payload)
        failing = list(report.get("failing_blocks") or [])
        if not failing:
            break

        round_entry: dict[str, Any] = {
            "round": round_idx + 1,
            "failing_blocks": failing,
            "regenerated": [],
        }

        blocks = payload.get("blocks") or []
        if not isinstance(blocks, list):
            break

        for block in blocks:
            if not isinstance(block, dict):
                continue
            rid = str(block.get("id") or "")
            if rid not in failing:
                continue
            try:
                regen_meta = _regenerate_block(block)
                round_entry["regenerated"].append(regen_meta)
            except Exception as exc:  # noqa: BLE001
                logger.exception("block regen failed %s", rid)
                round_entry.setdefault("errors", []).append({rid: str(exc)[:200]})

        if "rf_conclusion" in failing:
            try:
                rf_meta = _regenerate_rf_conclusion(payload)
                round_entry["regenerated"].append(rf_meta)
            except Exception as exc:  # noqa: BLE001
                logger.exception("rf conclusion regen failed")
                round_entry.setdefault("errors", []).append({"rf_conclusion": str(exc)[:200]})

        rounds_log.append(round_entry)
        payload = finalize_blocks_payload(payload)

    final_report = check_blocks_payload(payload)
    still_failing = list(final_report.get("failing_blocks") or [])

    keep_on_critic = _truthy("DIGEST_BLOCK_REGEN_KEEP_ON_CRITIC_ONLY", "1")
    keep_on_sources = _truthy("DIGEST_BLOCK_REGEN_KEEP_ON_SOURCES_ONLY", "1")

    if still_failing and _truthy("DIGEST_BLOCK_REGEN_SUPPRESS_FAILING", "1"):
        blocks = payload.get("blocks") or []
        if isinstance(blocks, list):
            suppress_ids = list(still_failing)
            if keep_on_critic or keep_on_sources:
                suppress_ids = [
                    rid
                    for rid in still_failing
                    if rid == "rf_conclusion" or not _failing_only_soft(rid, final_report)
                ]
                for rid in still_failing:
                    if rid not in suppress_ids and rid != "rf_conclusion":
                        payload.setdefault("regen_exhausted_blocks", []).append(rid)
                degraded: list[str] = list(payload.get("regen_degraded_blocks") or [])
                for block in blocks:
                    if not isinstance(block, dict):
                        continue
                    rid = str(block.get("id") or "")
                    if rid in still_failing and rid not in suppress_ids and _has_source_soft_alerts(
                        final_report, rid
                    ):
                        block["sources_ok"] = False
                        if rid not in degraded:
                            degraded.append(rid)
                if degraded:
                    payload["regen_degraded_blocks"] = degraded
            kept = [
                b
                for b in blocks
                if isinstance(b, dict) and str(b.get("id") or "") not in suppress_ids
            ]
            suppressed = [rid for rid in suppress_ids if rid != "rf_conclusion"]
            payload["blocks"] = kept
            if "rf_conclusion" in suppress_ids:
                payload["rf_conclusion"] = {"digest_text": "", "events_used": []}
            payload["regen_suppressed_blocks"] = suppressed
            payload = finalize_blocks_payload(payload)
            final_report = check_blocks_payload(payload)

    if payload.get("regen_degraded_blocks") or payload.get("regen_suppressed_blocks"):
        payload["quality_flag"] = "degraded"

    existing_rounds = payload.get("block_regen_rounds") or []
    if not isinstance(existing_rounds, list):
        existing_rounds = []
    pass_label = os.environ.get("DIGEST_REGEN_PASS_LABEL", "post_assemble").strip() or "post_assemble"
    for round_entry in rounds_log:
        round_entry["pass"] = pass_label

    payload["block_regen_at_utc"] = _utc_now()
    payload["block_regen_rounds"] = existing_rounds + rounds_log
    BLOCKS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "status": "ok" if final_report.get("passing") else "degraded",
        "rounds": rounds_log,
        "final_report": final_report,
        "suppressed_blocks": suppressed,
        "generated_at_utc": _utc_now(),
    }
    DEBUG_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    summary = run_block_regen()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("status") in ("ok", "skipped", "degraded") else 1


if __name__ == "__main__":
    raise SystemExit(main())
