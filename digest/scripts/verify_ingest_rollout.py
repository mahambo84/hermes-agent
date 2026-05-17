#!/usr/bin/env python3
"""Приёмка rollout ingest worker (05:30 Military Digest). Exit 0 = критерии выполнены."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
RUNTIME = HERMES_HOME / "digest" / "runtime"
JOBS_FILE = HERMES_HOME / "cron" / "jobs.json"
MORNING_JOB_ID = "80e6e9a1e0ba"
MAX_SCRIPT_CHARS = int(os.environ.get("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS", "48000"))
MAX_USER_MSG_CHARS = 48_000
ARTIFACT_MAX_AGE_HOURS = float(os.environ.get("HERMES_DIGEST_ARTIFACT_MAX_AGE_HOURS", "3"))


def _parse_utc_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _artifact_fresh(path: Path, reference: datetime | None, max_age_hours: float) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"missing {path.name}"
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    if reference is None:
        return True, f"mtime={mtime.isoformat()} (no reference)"
    age = mtime - reference
    limit = timedelta(hours=max_age_hours)
    if age < timedelta(0):
        return True, f"mtime={mtime.isoformat()} (before reference, ok)"
    ok = age <= limit
    return ok, f"mtime={mtime.isoformat()} age_vs_run={age} max={limit}"


def _queue_stats() -> dict:
    path = RUNTIME / "ingest_queue.jsonl"
    if not path.is_file():
        return {"exists": False, "pending": 0, "processing": 0, "processed": 0}
    pending = processing = processed = failed = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        st = str(row.get("status") or "")
        if st == "pending":
            pending += 1
        elif st == "processing":
            processing += 1
        elif st == "processed":
            processed += 1
        elif st == "failed":
            failed += 1
    return {
        "exists": True,
        "pending": pending,
        "processing": processing,
        "processed": processed,
        "failed": failed,
    }


def _latest_session_user_chars() -> tuple[int | None, str | None]:
    sessions = sorted((HERMES_HOME / "sessions").glob("session_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not sessions:
        return None, None
    latest = sessions[0]
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None, str(latest)
    for msg in data.get("messages") or []:
        if msg.get("role") == "user":
            content = msg.get("content") or ""
            return len(str(content)), str(latest.name)
    return 0, str(latest.name)


def main() -> int:
    report: dict = {"ok": True, "checks": []}

    def check(name: str, passed: bool, detail: str) -> None:
        report["checks"].append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            report["ok"] = False

    q = _queue_stats()
    check(
        "ingest_queue_no_stuck_processing",
        q.get("processing", 0) == 0,
        f"queue={q}",
    )
    check(
        "ingest_queue_drained_or_absent",
        not q.get("exists") or q.get("pending", 0) == 0,
        f"pending={q.get('pending', 0)}",
    )

    evidence_path = RUNTIME / "evidence_table_latest.json"
    if evidence_path.is_file():
        ev = json.loads(evidence_path.read_text(encoding="utf-8"))
        check("evidence_table_exists", True, f"events_total={ev.get('events_total', 0)}")
    else:
        check("evidence_table_exists", False, "missing evidence_table_latest.json")

    user_chars, sess = _latest_session_user_chars()
    if user_chars is not None:
        check(
            "cron_user_message_under_48kb",
            user_chars < MAX_USER_MSG_CHARS,
            f"session={sess} chars={user_chars} max={MAX_USER_MSG_CHARS}",
        )

    if JOBS_FILE.is_file():
        jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8")).get("jobs") or []
        job = next((j for j in jobs if j.get("id") == MORNING_JOB_ID), None)
        if job:
            check(
                "morning_job_last_status_ok",
                str(job.get("last_status") or "") == "ok",
                f"last_status={job.get('last_status')} error={job.get('last_error')}",
            )
            delivery_err = job.get("last_delivery_error")
            check(
                "morning_job_delivery",
                not delivery_err,
                f"last_delivery_error={delivery_err}",
            )
            last_run_at = _parse_utc_timestamp(job.get("last_run_at"))
            if last_run_at:
                for artifact_name in ("editorial_chain_latest.json", "digest_draft_latest.json"):
                    artifact_path = RUNTIME / artifact_name
                    fresh, detail = _artifact_fresh(
                        artifact_path, last_run_at, ARTIFACT_MAX_AGE_HOURS
                    )
                    check(f"artifact_fresh_{artifact_name}", fresh, detail)

    scripts_dir = HERMES_HOME / "digest" / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        from digest_editorial_diagnostics import build_report as build_editorial_report

        editorial = build_editorial_report()
        for row in editorial.get("checks") or []:
            check(
                f"editorial_{row.get('name')}",
                bool(row.get("ok")),
                str(row.get("detail") or ""),
            )
    except Exception as exc:  # noqa: BLE001
        check("editorial_diagnostics", False, str(exc)[:500])

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
