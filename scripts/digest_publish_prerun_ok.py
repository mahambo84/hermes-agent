#!/usr/bin/env python3
"""Prerun для ручной публикации: только проверка ok_to_publish, без повторного collect."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERMES_HOME = Path(__file__).resolve().parents[1]
HEALTH = HERMES_HOME / "digest" / "scripts" / "digest_pipeline_health.py"


def main() -> int:
    proc = subprocess.run(
        [sys.executable, str(HEALTH), "--json"],
        cwd=str(HERMES_HOME),
        capture_output=True,
        text=True,
        check=False,
    )
    if not (proc.stdout or "").strip():
        sys.stderr.write(proc.stderr or "health check produced no stdout\n")
        return 2

    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        sys.stderr.write(proc.stdout or "invalid health json\n")
        return 2

    rec = str(report.get("recommendation") or "")
    allowed = {"ok_to_publish", "reap_or_investigate"}
    if rec not in allowed:
        sys.stderr.write(f"recommendation={rec!r}, publish blocked\n")
        return 1

    arts = {a.get("name"): a for a in report.get("artifacts") or []}
    draft = arts.get("digest_draft_latest.json") or {}
    evidence = arts.get("evidence_table_latest.json") or {}
    if not draft.get("exists") or not evidence.get("exists"):
        sys.stderr.write("missing digest_draft or evidence_table\n")
        return 1
    if (evidence.get("events_total") or 0) < 1:
        sys.stderr.write("evidence_table has no events\n")
        return 1

    print("## DIGEST_PIPELINE_COMPLETE slot=publish-prerun", flush=True)
    print(f"recommendation={rec}", flush=True)
    print(f"events_total={evidence.get('events_total')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
