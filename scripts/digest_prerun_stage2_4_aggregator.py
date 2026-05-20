#!/usr/bin/env python3
"""Диагностический прогон 2.4: только type=aggregator (3 BM-источника)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_CATALOG = _ROOT / "digest" / "sources_aggregator_only.yaml"

os.environ.setdefault("HERMES_DIGEST_SOURCES_FILE", str(_CATALOG))
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC", "900")
os.environ.setdefault("HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC", "60")
os.environ.setdefault("DIGEST_ORCHESTRATOR_PARALLEL_WORKERS", "4")
os.environ.setdefault("HERMES_DIGEST_ORCHESTRATOR_RESUME", "0")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from digest_collect_daily_runner import run_daily_slot  # noqa: E402

if __name__ == "__main__":
    if not _CATALOG.is_file():
        print(f"Missing catalog: {_CATALOG}", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(run_daily_slot("prerun-aggregator-only"))
