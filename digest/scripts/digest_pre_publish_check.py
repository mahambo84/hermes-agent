#!/usr/bin/env python3
"""Pre-publish per-block quality checks (linter + RAG + legacy gate)."""

from __future__ import annotations

import os
from typing import Any


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _paragraph_count(text: str) -> int:
    return len([p for p in (text or "").split("\n\n") if p.strip()])


def check_block(
    block: dict[str, Any],
    *,
    all_blocks: list[dict[str, Any]] | None = None,
    assessment_rows: list[dict[str, Any]] | None = None,
) -> tuple[bool, list[str]]:
    """Return (passing, alerts) for a single block."""
    alerts: list[str] = []
    rid = str(block.get("id") or "")
    text = str(block.get("digest_text") or "").strip()
    if not text:
        return False, [f"empty_block:{rid}"]

    editorial = block.get("editorial_meta") if isinstance(block.get("editorial_meta"), dict) else {}
    critic = editorial.get("critic") if isinstance(editorial.get("critic"), dict) else {}
    if critic.get("approved") is False:
        alerts.append(f"critic_rejected:{rid}")

    try:
        from digest_text_linter import lint_block  # noqa: WPS433

        alerts.extend(lint_block(block))
    except ImportError:
        pass

    if block.get("sources_ok") is False:
        alerts.append(f"block_sources_mismatch:{rid}")

    if _truthy("DIGEST_PRE_PUBLISH_REQUIRE_SOURCES", "0") and assessment_rows is not None:
        used = block.get("events_used") or []
        order = [str(x) for x in used if x] if isinstance(used, list) else []
        by_id = {str(r.get("news_id")): r for r in assessment_rows if r.get("news_id")}
        url_rows = [by_id[nid] for nid in order if nid in by_id and str(by_id[nid].get("url") or "").strip()]
        para_n = _paragraph_count(text)
        if para_n >= 2 and not url_rows:
            alerts.append(f"block_no_sources:{rid}")
        elif url_rows and _truthy("DIGEST_SOURCES_RELEVANCE_CHECK", "1"):
            try:
                from digest_publish_format import validate_block_sources_relevance  # noqa: WPS433

                ok_src, src_alerts = validate_block_sources_relevance(text, url_rows)
                alerts.extend(src_alerts)
                if not ok_src:
                    alerts.append(f"block_sources_mismatch:{rid}")
            except ImportError:
                pass

    if _truthy("DIGEST_QUALITY_RAG_VALIDATE", "1"):
        try:
            from digest_quality_index import validate_block_against_corpus  # noqa: WPS433

            sev = os.environ.get("DIGEST_PRE_PUBLISH_RAG_SEVERITY", "block").strip().lower()
            ok, rag_alerts = validate_block_against_corpus(text, rid, severity=sev)
            alerts.extend(rag_alerts)
            if not ok:
                alerts.append(f"rag_block_failed:{rid}")
        except ImportError:
            pass

    passing = len(alerts) == 0
    if _truthy("DIGEST_PRE_PUBLISH_WARN_ONLY", "0") and alerts:
        passing = True
    return passing, alerts


def check_rf_conclusion(
    rf: dict[str, Any],
    blocks: list[dict[str, Any]],
    *,
    intro_text: str = "",
) -> tuple[bool, list[str]]:
    alerts: list[str] = []
    rf_text = str(rf.get("digest_text") or "").strip()
    if not rf_text:
        return False, ["empty_rf_conclusion"]

    try:
        from digest_text_linter import lint_text  # noqa: WPS433

        alerts.extend(lint_text(rf_text, region_id="rf_conclusion"))
    except ImportError:
        pass

    try:
        from digest_content_quality import (  # noqa: WPS433
            validate_rf_conclusion_grounding,
            validate_rf_conclusion_intro_coverage,
        )

        grounded, ground_alerts = validate_rf_conclusion_grounding(rf_text, blocks)
        if not grounded:
            alerts.extend(ground_alerts)
        covered, cover_alerts = validate_rf_conclusion_intro_coverage(rf_text, intro_text)
        if not covered:
            alerts.extend(cover_alerts)
    except ImportError:
        pass

    try:
        from digest_publish_format import _is_template_rf_conclusion  # noqa: WPS433

        if _is_template_rf_conclusion(rf_text):
            alerts.append("rf_conclusion_template_blocked")
    except ImportError:
        pass

    return len(alerts) == 0, alerts


def check_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Full pre-publish report."""
    blocks = [b for b in (payload.get("blocks") or []) if isinstance(b, dict)]
    block_results: dict[str, dict[str, Any]] = {}
    failing: list[str] = []
    all_alerts: list[str] = []

    assessment_rows: list[dict[str, Any]] | None = None
    if _truthy("DIGEST_PRE_PUBLISH_REQUIRE_SOURCES", "0") or _truthy("DIGEST_SOURCES_RELEVANCE_CHECK", "0"):
        try:
            from digest_publish_format import load_assessment_rows, load_pipeline_assessment_rows  # noqa: WPS433

            assessment_rows = load_pipeline_assessment_rows()
            if not assessment_rows:
                assessment_rows = load_assessment_rows()
        except ImportError:
            assessment_rows = None

    intro_text = ""
    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        intro_text = str(intro.get("digest_text") or "").strip()

    for block in blocks:
        rid = str(block.get("id") or "")
        passing, alerts = check_block(block, all_blocks=blocks, assessment_rows=assessment_rows)
        block_results[rid] = {"passing": passing, "alerts": alerts}
        all_alerts.extend(alerts)
        if not passing:
            failing.append(rid)

    rf = payload.get("rf_conclusion")
    rf_result: dict[str, Any] = {"passing": True, "alerts": []}
    if isinstance(rf, dict) and str(rf.get("digest_text") or "").strip():
        rf_pass, rf_alerts = check_rf_conclusion(rf, blocks, intro_text=intro_text)
        rf_result = {"passing": rf_pass, "alerts": rf_alerts}
        all_alerts.extend(rf_alerts)
        if not rf_pass:
            failing.append("rf_conclusion")

    legacy_ok = True
    legacy_errors: list[str] = []
    if _truthy("DIGEST_PUBLISH_GATE", "1"):
        try:
            from digest_publish_gate import validate_blocks_payload  # noqa: WPS433

            legacy_ok, legacy_errors = validate_blocks_payload(payload)
            all_alerts.extend(legacy_errors)
        except ImportError:
            pass

    passing = not failing and legacy_ok
    return {
        "passing": passing,
        "failing_blocks": failing,
        "block_results": block_results,
        "rf_conclusion": rf_result,
        "legacy_gate": {"ok": legacy_ok, "errors": legacy_errors},
        "alerts": all_alerts[:80],
        "alert_count": len(all_alerts),
    }


def main() -> int:
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--blocks",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "runtime" / "digest_blocks_latest.json",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    if not args.blocks.is_file():
        print(json.dumps({"passing": False, "reason": "missing_blocks"}, ensure_ascii=False))
        return 1

    payload = json.loads(args.blocks.read_text(encoding="utf-8"))
    report = check_blocks_payload(payload)
    out_json = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json + "\n", encoding="utf-8")
    print(out_json)
    return 0 if report.get("passing") else 1


if __name__ == "__main__":
    raise SystemExit(main())
