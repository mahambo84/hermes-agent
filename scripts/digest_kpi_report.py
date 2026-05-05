#!/usr/bin/env python3
"""
Обертка для cron: вызывает расчет KPI/SLA дайджеста.

* После kpi_report.py запускает honcho_observations.py (только source health).
"""

from __future__ import annotations

import runpy
import subprocess
import sys


KPI_PATH = "/home/maksim/.hermes/digest/scripts/kpi_report.py"
OBS_PATH = "/home/maksim/.hermes/digest/scripts/honcho_observations.py"


if __name__ == "__main__":
    sys.argv = [KPI_PATH, "--days", "7"]
    try:
        runpy.run_path(KPI_PATH, run_name="__main__")
    except SystemExit:
        pass
    try:
        subprocess.run(
            [sys.executable, OBS_PATH],
            check=False,
            timeout=120,
            capture_output=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[digest_kpi_report] honcho_observations failed: {exc}", file=sys.stderr)
