#!/usr/bin/env python3
"""
Расчет KPI/SLA по конвейеру дайджеста (суточное/недельное окно).

* Учитывается только расписание по артефактам в cron/output и опционально feedback.
* Метрики деградации источников и Telegram-алерты по ним отключены.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


CRON_JOBS = Path("/home/maksim/.hermes/cron/jobs.json")
CRON_OUTPUT = Path("/home/maksim/.hermes/cron/output")
FEEDBACK_STORE = Path("/home/maksim/.hermes/digest/runtime/feedback_store.jsonl")
REPORT_FILE = Path("/home/maksim/.hermes/digest/runtime/kpi_report.json")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path, fallback: dict) -> dict:
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def count_feedback(days: int) -> int:
    if not FEEDBACK_STORE.exists():
        return 0
    threshold = now_utc() - timedelta(days=days)
    count = 0
    for line in FEEDBACK_STORE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        ts = datetime.fromisoformat(rec["submitted_at"])
        if ts >= threshold:
            count += 1
    return count


def count_outputs_for_job(job_id: str, days: int) -> int:
    out_dir = CRON_OUTPUT / job_id
    if not out_dir.exists():
        return 0
    threshold = now_utc() - timedelta(days=days)
    total = 0
    for file in out_dir.iterdir():
        if not file.is_file() or not file.name.endswith(".md"):
            continue
        stem = file.stem
        try:
            ts = datetime.strptime(stem, "%Y-%m-%d_%H-%M-%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= threshold:
            total += 1
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Расчет KPI и SLA по дайджесту")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    data = read_json(CRON_JOBS, {"jobs": []})
    jobs = data.get("jobs", [])
    digest_jobs = [j for j in jobs if j.get("name", "").startswith("Military Digest ")]

    period_days = max(1, args.days)
    daily_slot_names = {
        "Military Digest 05:30",
        "Military Digest 17:30",
    }
    expected_runs = period_days * 2
    actual_runs = 0
    run_details = []

    for job in digest_jobs:
        if job.get("name") not in daily_slot_names:
            continue
        cnt = count_outputs_for_job(job["id"], period_days)
        actual_runs += cnt
        run_details.append({"job": job["name"], "runs": cnt, "job_id": job["id"]})

    schedule_success_rate = round(actual_runs / expected_runs, 3) if expected_runs else 0.0
    feedback_count = count_feedback(period_days)

    report = {
        "generated_at": now_utc().isoformat(),
        "window_days": period_days,
        "kpi": {
            "expected_digest_runs": expected_runs,
            "actual_digest_runs": actual_runs,
            "schedule_success_rate": schedule_success_rate,
            "feedback_records": feedback_count,
            "target_schedule_success_rate": 0.95,
        },
        "details": run_details,
        "acceptance_snapshot": {
            "schedule_ok": schedule_success_rate >= 0.95,
            "feedback_loop_active": feedback_count >= 1,
            "weekly_window_checked": period_days >= 7,
        },
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
