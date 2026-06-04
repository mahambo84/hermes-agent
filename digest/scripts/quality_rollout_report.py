#!/usr/bin/env python3
"""Сводный отчёт quality rollout v12: diagnostics + KPI + rollback hints."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(__file__).resolve().parents[2]
RUNTIME = HERMES_HOME / "digest" / "runtime"
DEFAULT_OUT = RUNTIME / "quality_rollout_latest.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {"_parse_error": str(path)}


def _rollout_env_status() -> dict[str, Any]:
    import os

    keys = [
        "DIGEST_QUALITY_ROLLOUT_ACTIVE",
        "DIGEST_QUALITY_ROLLOUT_PHASE",
        "DIGEST_QUALITY_RAG_VALIDATE",
        "DIGEST_QUALITY_RAG_SEVERITY",
        "DIGEST_QUALITY_STYLE_REFERENCE_VALIDATE",
        "DIGEST_RULES_DIAGNOSTICS",
        "DIGEST_PUBLISH_GATE_STRICT",
        "DIGEST_STYLE_METRICS_BLOCK",
        "DIGEST_TOPIC_CLASSIFIER",
        "DIGEST_BLOCKS_ASSEMBLY_MODE",
        "DIGEST_BLOCKS_EDITORIAL",
        "DIGEST_BLOCKS_STYLE_EXAMPLES",
        "DIGEST_PRE_PUBLISH_CHECK",
        "DIGEST_BLOCK_REGEN",
        "DIGEST_TEXT_LINTER",
    ]
    return {k: os.environ.get(k, "") for k in keys}


def build_report(
    *,
    assessments_path: Path,
    blocks_path: Path,
    run_diagnostics: bool = True,
) -> dict[str, Any]:
    assessments = _load_json(assessments_path)
    blocks = _load_json(blocks_path)
    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "rollout_env": _rollout_env_status(),
        "rollback": {
            "baseline_env": str(HERMES_HOME / "digest" / "config" / "quality_rollout_baseline.env"),
            "rollback_script": str(HERMES_HOME / "digest" / "scripts" / "quality_rollout_rollback.sh"),
            "snapshot_env": str(RUNTIME / "quality_env_snapshot_latest.env"),
        },
        "artifacts": {
            "assessments": str(assessments_path),
            "blocks": str(blocks_path),
            "assessments_present": assessments_path.is_file(),
            "blocks_present": blocks_path.is_file(),
        },
    }

    blockers: list[str] = []
    warnings: list[str] = []

    if not blocks_path.is_file():
        blockers.append("missing_digest_blocks")
    if not assessments_path.is_file():
        warnings.append("missing_assessments")

    if run_diagnostics:
        try:
            from digest_rules_diagnostics import run_diagnostics  # noqa: WPS433

            diag = run_diagnostics(
                assessments_path=assessments_path if assessments_path.is_file() else None,
                blocks_path=blocks_path if blocks_path.is_file() else None,
                stages={"all"},
            )
            report["diagnostics"] = diag
            for rec in diag.get("recommendations") or []:
                warnings.append(f"diag:{rec}")
            lint = diag.get("rules_lint") or {}
            if lint.get("blockers"):
                blockers.extend([f"lint:{b}" for b in lint["blockers"]])
        except Exception as exc:  # noqa: BLE001
            report["diagnostics_error"] = str(exc)
            warnings.append("diagnostics_failed")

    try:
        from digest_quality_report import build_quality_report  # noqa: WPS433

        if blocks:
            report["quality_kpi"] = build_quality_report(blocks)
    except Exception as exc:  # noqa: BLE001
        report["quality_kpi_error"] = str(exc)

    try:
        from digest_quality_index import quality_corpus_version  # noqa: WPS433

        report["quality_corpus_version"] = quality_corpus_version()
    except ImportError:
        pass

    if blocks:
        report["composition_rules_version"] = blocks.get("composition_rules_version")
        report["rules_hash"] = blocks.get("rules_hash")
        rag = blocks.get("rag_alerts") or []
        report["rag_alerts_count"] = len(rag) if isinstance(rag, list) else 0

    if _rollout_env_status().get("DIGEST_QUALITY_ROLLOUT_ACTIVE") == "1":
        warnings.append("rollout_active: use rollback.sh to revert env")

    report["blockers"] = blockers
    report["warnings"] = warnings
    report["status"] = "ok" if not blockers else "blocked"
    return report


def main() -> int:
    if str(HERMES_HOME / "digest" / "scripts") not in sys.path:
        sys.path.insert(0, str(HERMES_HOME / "digest" / "scripts"))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assessments", type=Path, default=RUNTIME / "news_assessments_latest.json")
    parser.add_argument("--blocks", type=Path, default=RUNTIME / "digest_blocks_latest.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--no-diagnostics", action="store_true")
    parser.add_argument("--fail-on-blockers", action="store_true")
    args = parser.parse_args()

    report = build_report(
        assessments_path=args.assessments,
        blocks_path=args.blocks,
        run_diagnostics=not args.no_diagnostics,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    for w in report.get("warnings") or []:
        print(f"WARN: {w}", file=sys.stderr)
    for b in report.get("blockers") or []:
        print(f"BLOCKER: {b}", file=sys.stderr)
    print(f"-> {args.output}", file=sys.stderr)
    if args.fail_on_blockers and report.get("status") == "blocked":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
