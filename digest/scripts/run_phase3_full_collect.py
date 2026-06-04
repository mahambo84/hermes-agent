#!/usr/bin/env python3
"""CLI entry for digest_collect_daily_runner (phase 3 full collect)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from digest_collect_daily_runner import run_daily_slot  # noqa: E402


def main() -> int:
    slot = os.environ.get("DIGEST_COLLECT_SLOT_LABEL", "phase3-full")
    return int(run_daily_slot(slot))


if __name__ == "__main__":
    raise SystemExit(main())
