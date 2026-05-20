#!/usr/bin/env python3
"""Профиль 05:30: operational catalog (без websites) (200+), максимальная полнота."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest_collect_daily_runner import run_daily_slot  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run_daily_slot("05:30"))
