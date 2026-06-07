#!/usr/bin/env python3
"""Профиль 04:00 (эксперимент): daily_full, окно ingest 24 ч."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest_collect_daily_runner import run_daily_slot  # noqa: E402

# * До apply_collect_env: setdefault в профиле не перезапишет уже заданное значение.
os.environ["HERMES_DIGEST_WINDOW_HOURS"] = "24"

if __name__ == "__main__":
    raise SystemExit(run_daily_slot("04:00"))
