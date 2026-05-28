#!/usr/bin/env python3
"""Report which assessed events reached the digest and why others were skipped."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME = DIGEST_ROOT / "runtime"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _base_id(nid: str) -> str:
    if "__v" in nid:
        return nid.rsplit("__v", 1)[0]
    if "__p" in nid:
        return nid.rsplit("__p", 1)[0]
    return nid


def _collect_used_ids(blocks_doc: dict[str, Any]) -> set[str]:
    used: set[str] = set()
    for key in ("intro_overture", "rf_conclusion"):
        sec = blocks_doc.get(key) or {}
        for nid in sec.get("events_used") or []:
            if nid:
                used.add(str(nid))
    for blk in blocks_doc.get("blocks") or []:
        for nid in blk.get("events_used") or []:
            if nid:
                used.add(str(nid))
    tails = blocks_doc.get("tails_block")
    if isinstance(tails, dict):
        for nid in tails.get("events_used") or []:
            if nid:
                used.add(str(nid))
    return used


def build_gap_report(
    *,
    evidence_path: Path,
    assessments_path: Path,
    blocks_path: Path,
) -> dict[str, Any]:
    from digest_content_quality import assessment_base_id  # noqa: WPS433
    from digest_oksm_classifier import classify_publication_block  # noqa: WPS433

    evidence = _load_json(evidence_path)
    assessments_doc = _load_json(assessments_path)
    blocks_doc = _load_json(blocks_path)

    evidence_ids = {str(e.get("event_id") or "") for e in (evidence.get("events") or []) if e.get("event_id")}
    assessed = assessments_doc.get("news_assessments") or []
    used_ids = _collect_used_ids(blocks_doc)

    rows: list[dict[str, Any]] = []
    for na in assessed:
        if not isinstance(na, dict):
            continue
        nid = str(na.get("news_id") or "").strip()
        if not nid:
            continue
        base = assessment_base_id(nid)
        in_evidence = base in evidence_ids or nid in evidence_ids
        in_digest = nid in used_ids or any(u.startswith(base) for u in used_ids)
        stage = "in_digest" if in_digest else ("assessed_only" if in_evidence else "orchestrator_only")
        rows.append(
            {
                "news_id": nid,
                "base_id": base,
                "significance_1_10": na.get("significance_1_10"),
                "publication_block": classify_publication_block(na),
                "stage": stage,
                "thesis_preview": str(na.get("thesis") or "")[:120],
            }
        )

    missing_high = [
        r
        for r in rows
        if r["stage"] != "in_digest" and int(r.get("significance_1_10") or 0) >= 7
    ]
    by_stage: dict[str, int] = {}
    for r in rows:
        by_stage[r["stage"]] = by_stage.get(r["stage"], 0) + 1

    return {
        "evidence_events_total": evidence.get("events_total", len(evidence_ids)),
        "assessments_total": len(rows),
        "used_in_digest": len([r for r in rows if r["stage"] == "in_digest"]),
        "missing_sig7_plus": missing_high,
        "by_stage": by_stage,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=RUNTIME / "evidence_table_latest.json")
    parser.add_argument("--assessments", type=Path, default=RUNTIME / "news_assessments_latest.json")
    parser.add_argument("--blocks", type=Path, default=RUNTIME / "digest_blocks_latest.json")
    parser.add_argument("--out", type=Path, default=RUNTIME / "digest_coverage_gap_latest.json")
    args = parser.parse_args()

    report = build_gap_report(
        evidence_path=args.evidence,
        assessments_path=args.assessments,
        blocks_path=args.blocks,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in report if k != "rows"}, ensure_ascii=False, indent=2))
    print(f"## COVERAGE_GAP written {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
