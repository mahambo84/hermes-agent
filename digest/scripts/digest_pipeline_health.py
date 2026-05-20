#!/usr/bin/env python3
"""Unified Military Digest pipeline health report (artifacts, cron, LM Studio)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
RUNTIME = HERMES_HOME / "digest" / "runtime"
CRON_JOBS = HERMES_HOME / "cron" / "jobs.json"
CRON_OUTPUT = HERMES_HOME / "cron" / "output"

LATEST_ARTIFACTS = [
    "pipeline_diagnostics_latest.json",
    "evidence_table_latest.json",
    "digest_draft_latest.json",
    "digest_assembled_latest.json",
    "editorial_chain_latest.json",
    "editorial_chain_last_run.json",
]

DIGEST_JOB_IDS = {
    "80e6e9a1e0ba": "Military Digest 05:30",
    "98f607388167": "Military Digest 17:30",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _artifact_row(name: str) -> dict[str, Any]:
    path = RUNTIME / name
    row: dict[str, Any] = {"name": name, "path": str(path), "exists": path.is_file()}
    if not path.is_file():
        return row
    row["mtime_utc"] = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            row["generated_at_utc"] = data.get("generated_at_utc") or data.get("generated_at")
            row["status"] = data.get("status")
            if "events_done" in data:
                row["events_done"] = data.get("events_done")
                row["events_total"] = data.get("events_total")
            if "events_total" in data and "events_done" not in data:
                row["events_total"] = data.get("events_total")
            if "window_hours" in data:
                row["window_hours"] = data.get("window_hours")
            if "final_text" in data:
                row["final_text_chars"] = len(str(data.get("final_text") or ""))
    except (json.JSONDecodeError, OSError) as exc:
        row["read_error"] = str(exc)
    gen = _parse_ts(row.get("generated_at_utc"))
    if gen:
        row["age_hours"] = round((_utc_now() - gen).total_seconds() / 3600.0, 2)
    elif row.get("mtime_utc"):
        mt = _parse_ts(row["mtime_utc"])
        if mt:
            row["age_hours"] = round((_utc_now() - mt).total_seconds() / 3600.0, 2)
    return row


def _lm_connections() -> dict[str, Any]:
    try:
        out = subprocess.run(
            ["ss", "-tnp"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        lines = [ln for ln in (out.stdout or "").splitlines() if ":1234" in ln]
        return {"count": len(lines), "sample": lines[:5]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": str(exc)}


def _digest_processes() -> list[str]:
    try:
        out = subprocess.run(
            ["ps", "aux"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        hits = []
        for line in (out.stdout or "").splitlines():
            if any(
                token in line
                for token in (
                    "collect_sources",
                    "digest_pipeline_orchestrator",
                    "delegate_profile",
                    "digest_collect",
                )
            ):
                hits.append(line.strip()[:200])
        return hits
    except (OSError, subprocess.TimeoutExpired):
        return []


def _cron_jobs_snapshot() -> list[dict[str, Any]]:
    if not CRON_JOBS.is_file():
        return []
    jobs = json.loads(CRON_JOBS.read_text(encoding="utf-8")).get("jobs") or []
    rows = []
    for job in jobs:
        jid = job.get("id")
        if jid not in DIGEST_JOB_IDS and not str(job.get("name", "")).startswith("Military Digest"):
            continue
        rows.append(
            {
                "id": jid,
                "name": job.get("name"),
                "last_status": job.get("last_status"),
                "last_run_at": job.get("last_run_at"),
                "schedule": job.get("schedule_display"),
            }
        )
    return rows


def _recommendation(artifacts: list[dict[str, Any]], processes: list[str]) -> str:
    editorial = next((a for a in artifacts if a["name"] == "editorial_chain_latest.json"), {})
    pipeline = next((a for a in artifacts if a["name"] == "pipeline_diagnostics_latest.json"), {})
    if processes:
        done = pipeline.get("events_done")
        total = pipeline.get("events_total")
        if isinstance(done, int) and isinstance(total, int) and done < total:
            return "wait"
    if editorial.get("exists") and editorial.get("status") == "ok":
        age = editorial.get("age_hours")
        if isinstance(age, (int, float)) and age <= 3 and (editorial.get("final_text_chars") or 0) >= 500:
            return "ok_to_publish"
    if processes:
        return "wait"
    return "reap_or_investigate"


def build_report() -> dict[str, Any]:
    artifacts = [_artifact_row(name) for name in LATEST_ARTIFACTS]
    processes = _digest_processes()
    report = {
        "checked_at_utc": _utc_now().isoformat(),
        "hermes_digest_window_hours": os.environ.get("HERMES_DIGEST_WINDOW_HOURS"),
        "artifacts": artifacts,
        "cron_jobs": _cron_jobs_snapshot(),
        "lm_studio_connections": _lm_connections(),
        "digest_processes": processes,
        "recommendation": _recommendation(artifacts, processes),
    }
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from digest_editorial_diagnostics import build_report as editorial_report  # noqa: WPS433

        report["editorial_checks"] = editorial_report()
    except Exception as exc:  # noqa: BLE001
        report["editorial_checks_error"] = str(exc)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Military Digest pipeline health")
    parser.add_argument("--json", action="store_true", help="Print JSON only")
    args = parser.parse_args()
    report = build_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not args.json:
        print("\n--- recommendation:", report["recommendation"], "---", file=sys.stderr)
    rec = report["recommendation"]
    if rec == "ok_to_publish":
        return 0
    if rec == "wait":
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
