#!/usr/bin/env python3
"""
email_failure_matrix.py — сбор доказательной базы по доставке email-дайджеста.

* Читает cron/jobs.json и собирает last_delivery_error/last_status по дайджест-задачам.
* Парсит ~/.hermes/logs/agent.log и errors.log за последние 7 дней
  на предмет SMTP/email-операций.
* Формирует:
    runtime/email_failure_matrix.json — структурированная матрица
    runtime/smtp_attempts_7d.csv      — попытки SMTP (host/port/timeout/elapsed/error)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

JOBS_PATH = Path("/home/maksim/.hermes/cron/jobs.json")
AGENT_LOG = Path("/home/maksim/.hermes/logs/agent.log")
ERRORS_LOG = Path("/home/maksim/.hermes/logs/errors.log")
OUT_MATRIX = Path("/home/maksim/.hermes/digest/runtime/email_failure_matrix.json")
OUT_CSV = Path("/home/maksim/.hermes/digest/runtime/smtp_attempts_7d.csv")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    cleaned = value.replace(",", ".").replace("Z", "+00:00")
    # * Логирование Python даёт "2026-04-30 03:30:23,725" (пробел вместо T).
    if " " in cleaned and "T" not in cleaned:
        cleaned = cleaned.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(cleaned)
    except Exception:  # noqa: BLE001
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def collect_jobs_matrix() -> list[dict]:
    if not JOBS_PATH.exists():
        return []
    data = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    out = []
    for job in data.get("jobs", []):
        name = job.get("name", "")
        if "Digest" not in name:
            continue
        deliver = job.get("deliver") or {}
        out.append(
            {
                "id": job.get("id"),
                "name": name,
                "last_run_at": job.get("last_run_at"),
                "last_status": job.get("last_status"),
                "last_delivery_error": job.get("last_delivery_error"),
                "deliver_targets": list(deliver.keys()) if isinstance(deliver, dict) else [],
                "schedule": job.get("schedule"),
            }
        )
    return out


SMTP_PATTERNS = [
    re.compile(r"smtp[_\-]send", re.IGNORECASE),
    re.compile(r"smtp[_\-]connect", re.IGNORECASE),
    re.compile(r"operation=email", re.IGNORECASE),
    re.compile(r"Email send (?:failed|ok)", re.IGNORECASE),
    re.compile(r"Connection unexpectedly closed", re.IGNORECASE),
    re.compile(r"smtp[a-zA-Z]*disconnect", re.IGNORECASE),
    # ! Реальные паттерны логов gateway.platforms.email — см. примеры в errors.log.
    re.compile(r"gateway\.platforms\.email", re.IGNORECASE),
    re.compile(r"\[Email\]", re.IGNORECASE),
    re.compile(r"IMAP connection", re.IGNORECASE),
]

ISO_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[\.,]\d+)?(?:[+-]\d{2}:?\d{2}|Z)?)"
)
KV_RE = re.compile(r"(\w+)=([^\s,]+)")


def scan_log(path: Path, threshold: datetime) -> list[dict]:
    if not path.exists():
        return []
    rows: list[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not any(p.search(line) for p in SMTP_PATTERNS):
                    continue
                ts_match = ISO_RE.search(line)
                ts = parse_iso(ts_match.group(1)) if ts_match else None
                if ts and ts < threshold:
                    continue
                kvs = dict(KV_RE.findall(line))
                rows.append(
                    {
                        "ts": ts.isoformat() if ts else None,
                        "log_file": path.name,
                        "host": kvs.get("host"),
                        "port": kvs.get("port"),
                        "timeout": kvs.get("timeout"),
                        "attempt": kvs.get("attempt"),
                        "elapsed_ms": kvs.get("elapsed_ms"),
                        "error": kvs.get("error"),
                        "raw": line.strip()[:400],
                    }
                )
    except Exception as exc:  # noqa: BLE001
        print(f"[email_failure_matrix] cannot scan {path}: {exc}", file=sys.stderr)
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ts", "log_file", "host", "port", "timeout", "attempt", "elapsed_ms", "error", "raw"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect email delivery evidence")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    threshold = now_utc() - timedelta(days=args.days)
    jobs_matrix = collect_jobs_matrix()
    smtp_rows = scan_log(AGENT_LOG, threshold) + scan_log(ERRORS_LOG, threshold)
    smtp_rows.sort(key=lambda r: r.get("ts") or "")

    success_fail = {"ok": 0, "fail": 0, "by_hour": {}}
    for j in jobs_matrix:
        bucket = (j.get("last_run_at") or "")[:13]
        if j.get("last_delivery_error"):
            success_fail["fail"] += 1
        else:
            success_fail["ok"] += 1
        success_fail["by_hour"][bucket] = success_fail["by_hour"].get(bucket, 0) + 1

    matrix = {
        "generated_at": now_utc().isoformat(),
        "window_days": args.days,
        "jobs": jobs_matrix,
        "summary": success_fail,
        "smtp_attempts_count": len(smtp_rows),
        "smtp_csv_path": str(OUT_CSV),
        "agent_log_seen": AGENT_LOG.exists(),
        "errors_log_seen": ERRORS_LOG.exists(),
    }
    OUT_MATRIX.parent.mkdir(parents=True, exist_ok=True)
    OUT_MATRIX.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(smtp_rows, OUT_CSV)

    print(json.dumps(matrix, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
