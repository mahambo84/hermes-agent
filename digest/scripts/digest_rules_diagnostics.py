#!/usr/bin/env python3
"""Diagnostics for v10/v11 rules application across assessments and blocks."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(__file__).resolve().parents[2]
RUNTIME = HERMES_HOME / "digest" / "runtime"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def diagnose_thesis(assessments: dict[str, Any]) -> dict[str, Any]:
    items = assessments.get("news_assessments") or []
    if not isinstance(items, list):
        items = []
    total = len(items)
    with_mode = sum(1 for it in items if isinstance(it, dict) and it.get("content_mode"))
    forbid_hits = sum(1 for it in items if isinstance(it, dict) and it.get("prose_forbid_hit"))
    without_thesis = sum(1 for it in items if isinstance(it, dict) and not str(it.get("thesis") or "").strip())
    return {
        "total": total,
        "with_content_mode": with_mode,
        "without_content_mode": total - with_mode,
        "prose_forbid_hit": forbid_hits,
        "empty_thesis": without_thesis,
        "rules_applied": assessments.get("rules_applied"),
    }


def diagnose_blocks(blocks: dict[str, Any]) -> dict[str, Any]:
    bl = blocks.get("blocks") or []
    if not isinstance(bl, list):
        bl = []
    rag = blocks.get("rag_alerts") or blocks.get("rag_alerts_summary") or []
    return {
        "block_count": len(bl),
        "composition_rules_version": blocks.get("composition_rules_version"),
        "rules_hash": blocks.get("rules_hash"),
        "quality_corpus_version": blocks.get("quality_corpus_version"),
        "rag_alerts_count": len(rag) if isinstance(rag, list) else 0,
    }


def diagnose_rag(blocks: dict[str, Any]) -> dict[str, Any]:
    summary = blocks.get("rag_alerts_summary") or {}
    if isinstance(summary, dict):
        return summary
    alerts = blocks.get("rag_alerts") or []
    return {"count": len(alerts), "items": alerts[:20] if isinstance(alerts, list) else []}


def diagnose_style_metrics(blocks: dict[str, Any]) -> dict[str, Any]:
    try:
        from digest_style_metrics import analyze_blocks_payload  # noqa: WPS433

        return analyze_blocks_payload(blocks)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "warnings": []}


def diagnose_text_linter(blocks: dict[str, Any]) -> dict[str, Any]:
    try:
        from digest_text_linter import lint_blocks_payload  # noqa: WPS433

        return lint_blocks_payload(blocks)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "alerts": []}


def diagnose_style_examples(blocks: dict[str, Any]) -> dict[str, Any]:
    alerts = blocks.get("rag_alerts") or []
    if not isinstance(alerts, list):
        alerts = []
    used = [a for a in alerts if isinstance(a, str) and "style_examples_used:" in a]
    return {"count": len(used), "items": used[:20]}


def diagnose_rules() -> dict[str, Any]:
    try:
        from lint_style_rules import lint_rules  # noqa: WPS433
        import yaml

        doc = yaml.safe_load((HERMES_HOME / "digest_style_rules.yaml").read_text(encoding="utf-8"))
        return lint_rules(doc if isinstance(doc, dict) else {})
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "blockers": [str(exc)]}


def run_diagnostics(
    *,
    assessments_path: Path | None,
    blocks_path: Path | None,
    stages: set[str],
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "stages": sorted(stages),
    }
    try:
        from digest_rules_registry import composition_rules_version, rules_hash  # noqa: WPS433

        report["composition_rules_version"] = composition_rules_version()
        report["rules_hash"] = rules_hash()
    except ImportError:
        pass

    assessments = _load_json(assessments_path) if assessments_path else {}
    blocks = _load_json(blocks_path) if blocks_path else {}

    if "thesis" in stages or "all" in stages:
        report["thesis"] = diagnose_thesis(assessments)
    if "blocks" in stages or "all" in stages:
        report["blocks"] = diagnose_blocks(blocks)
    if "rag" in stages or "all" in stages:
        report["rag"] = diagnose_rag(blocks)
    if "style_metrics" in stages or "all" in stages:
        report["style_metrics"] = diagnose_style_metrics(blocks)
    if "text_linter" in stages or "all" in stages:
        report["text_linter"] = diagnose_text_linter(blocks)
    if "style_examples" in stages or "all" in stages:
        report["style_examples_used"] = diagnose_style_examples(blocks)
    if "rules" in stages or "all" in stages:
        report["rules_lint"] = diagnose_rules()

    recs: list[str] = []
    th = report.get("thesis") or {}
    if th.get("without_content_mode", 0) > 0:
        recs.append("Запустить polish_assessments_payload на news_assessments.")
    if th.get("prose_forbid_hit", 0) > 0:
        recs.append("Проверить thesis с prose_forbid_hit; включить DIGEST_FORBID_PROSE_DROP при необходимости.")
    lint = report.get("rules_lint") or {}
    if lint.get("blockers"):
        recs.append("Исправить blockers lint_style_rules перед выпуском.")
    tl = report.get("text_linter") or {}
    if tl.get("alert_count", 0) > 0:
        recs.append("Запустить digest_block_regen или исправить text_linter alerts.")
    report["recommendations"] = recs
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all", help="all|thesis|blocks|rules|rag")
    parser.add_argument("--assessments", type=Path, default=RUNTIME / "news_assessments_latest.json")
    parser.add_argument("--blocks", type=Path, default=RUNTIME / "digest_blocks_latest.json")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    stages = {s.strip() for s in args.stage.split(",") if s.strip()}
    if "all" in stages:
        stages = {"all"}

    report = run_diagnostics(
        assessments_path=args.assessments,
        blocks_path=args.blocks,
        stages=stages,
    )
    out_path = args.output
    if out_path is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_path = RUNTIME / f"rules_diagnostics_{ts}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    for rec in report.get("recommendations") or []:
        print(f"REC: {rec}", file=sys.stderr)
    print(f"-> {out_path}", file=sys.stderr)
    lint = report.get("rules_lint") or {}
    return 0 if lint.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
