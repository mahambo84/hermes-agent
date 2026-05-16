#!/usr/bin/env python3
"""Проверка бюджета cron Script Output после компактного stdout и лимита scheduler."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
MAX_SCRIPT_CHARS = int(os.environ.get("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS", "48000"))
COLLECT_PATH = HERMES_HOME / "digest" / "scripts" / "collect_sources.py"
AGENT_ROOT = HERMES_HOME / "hermes-agent"

sys.path.insert(0, str(AGENT_ROOT))
sys.path.insert(0, str(COLLECT_PATH.parent))

spec = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
cs = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(cs)

from cron.scheduler import _truncate_script_output  # noqa: E402


def main() -> int:
    heavy = [{"title": "t" * 200, "body": "b" * 5000, "link": f"https://ex/{i}"} for i in range(80)]
    payload = {
        "run_context": {"report_type": "daily", "source_window_hours": 48},
        "source_snapshots": {
            "rss": {"status": "ok", "items": heavy, "feeds_ok": 10},
            "telegram": {"status": "ok", "items": heavy[:10], "per_source": []},
        },
        "evidence_table": {"events_total": 5, "events_preview": []},
    }
    summary = cs.build_cron_stdout_summary(payload)
    raw = json.dumps(summary, ensure_ascii=False)
    truncated = _truncate_script_output(raw, MAX_SCRIPT_CHARS)
    ok_size = len(truncated) <= MAX_SCRIPT_CHARS
    print(json.dumps({
        "summary_chars": len(raw),
        "truncated_chars": len(truncated),
        "max_allowed": MAX_SCRIPT_CHARS,
        "within_budget": ok_size,
        "has_runtime_artifacts": "runtime_artifacts" in summary,
    }, ensure_ascii=False, indent=2))
    return 0 if ok_size and len(raw) < 100_000 else 1


if __name__ == "__main__":
    raise SystemExit(main())
