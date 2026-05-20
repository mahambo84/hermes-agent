#!/usr/bin/env python3
"""Прогон 3: операционный полный каталог (RSS+TG+X+agg, без websites)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_CATALOG = _ROOT / "digest" / "sources_operational_full.yaml"

os.environ.setdefault("HERMES_DIGEST_SOURCES_FILE", str(_CATALOG))
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC", "0")
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC", "1800")
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC", "1200")
os.environ.setdefault("HERMES_SOCIAL_BROWSER_MAX_WORKERS", "6")
os.environ.setdefault("DIGEST_ORCHESTRATOR_PARALLEL_WORKERS", "4")
os.environ.setdefault("HERMES_DIGEST_ORCHESTRATOR_RESUME", "0")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest_collect_daily_runner import run_daily_slot  # noqa: E402

if __name__ == "__main__":
    if not _CATALOG.is_file():
        print(f"Missing catalog: {_CATALOG}", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(run_daily_slot("prerun-operational-full"))
