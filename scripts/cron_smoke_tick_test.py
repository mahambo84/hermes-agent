#!/usr/bin/env python3
"""One-shot marker for gateway cron-ticker smoke test."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

marker = Path("/home/maksim/.hermes/digest/runtime/cron_smoke_tick_marker.json")
payload = {
    "ok": True,
    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    "source": "cron_smoke_tick_test.py",
}
marker.parent.mkdir(parents=True, exist_ok=True)
marker.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print("CRON_SMOKE_TICK_OK")
