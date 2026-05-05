#!/usr/bin/env python3
"""
Техобслуживание пайплайна дайджеста:
- очищает старые артефакты cron/digest runtime
- подрезает большие логи до последних строк
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


HERMES_HOME = Path("/home/maksim/.hermes")
CRON_OUTPUT = HERMES_HOME / "cron" / "output"
DIGEST_RUNTIME = HERMES_HOME / "digest" / "runtime"
LOGS_DIR = HERMES_HOME / "logs"
CRON_OUTPUT_LOG = HERMES_HOME / "cron_output.log"
REPORT_FILE = DIGEST_RUNTIME / "cleanup_report.json"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def remove_older_than(root: Path, days: int, pattern: str) -> int:
    if not root.exists():
        return 0
    cutoff = now_utc() - timedelta(days=days)
    removed = 0
    for path in root.rglob(pattern):
        if not path.is_file():
            continue
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if mtime < cutoff:
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def trim_file_lines(path: Path, keep_last_lines: int) -> bool:
    if not path.exists() or not path.is_file():
        return False
    content = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if len(content) <= keep_last_lines:
        return False
    path.write_text("\n".join(content[-keep_last_lines:]) + "\n", encoding="utf-8")
    return True


def main() -> None:
    report: dict = {
        "generated_at": now_utc().isoformat(),
        "policy": {
            "cron_output_retention_days": 14,
            "digest_runtime_retention_days": 14,
            "logs_trim_last_lines": 4000,
        },
        "actions": {},
    }

    removed_cron_md = remove_older_than(CRON_OUTPUT, days=14, pattern="*.md")
    removed_runtime = remove_older_than(DIGEST_RUNTIME, days=14, pattern="*.json*")

    trimmed = []
    if trim_file_lines(CRON_OUTPUT_LOG, keep_last_lines=4000):
        trimmed.append(str(CRON_OUTPUT_LOG))
    for log_file in LOGS_DIR.glob("*.log"):
        if trim_file_lines(log_file, keep_last_lines=4000):
            trimmed.append(str(log_file))

    report["actions"] = {
        "removed_cron_output_md": removed_cron_md,
        "removed_digest_runtime_json": removed_runtime,
        "trimmed_files": trimmed,
    }

    DIGEST_RUNTIME.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
