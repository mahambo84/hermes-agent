#!/usr/bin/env python3
"""Диагностический прогон 2.5: только X (social_browser), 41 профиль."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_X_CATALOG = _ROOT / "digest" / "sources_x_only.yaml"

os.environ.setdefault("HERMES_DIGEST_SOURCES_FILE", str(_X_CATALOG))
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC", "1800")
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC", "1200")
os.environ.setdefault("HERMES_SOCIAL_BROWSER_MAX_WORKERS", "6")
os.environ.setdefault("HERMES_STRICT_FULLTEXT_WORKERS", "6")
os.environ.setdefault("DIGEST_ORCHESTRATOR_PARALLEL_WORKERS", "4")
os.environ.setdefault("HERMES_DIGEST_ORCHESTRATOR_RESUME", "0")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest_collect_daily_runner import run_daily_slot  # noqa: E402

if __name__ == "__main__":
    if not _X_CATALOG.is_file():
        print(f"Missing catalog: {_X_CATALOG}", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(run_daily_slot("prerun-x-only"))
