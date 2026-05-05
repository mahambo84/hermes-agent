#!/usr/bin/env python3
"""Preflight wrapper for model dispatcher before model-aware cron jobs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


DISPATCHER_SCRIPT = Path("/home/maksim/.hermes/scripts/model_dispatcher.py")


def main() -> None:
    if not DISPATCHER_SCRIPT.exists():
        payload = {
            "status": "error",
            "error": f"dispatcher_not_found:{DISPATCHER_SCRIPT}",
        }
        print(json.dumps(payload, ensure_ascii=False))
        print(json.dumps({"wakeAgent": False}, ensure_ascii=False))
        return

    try:
        proc = subprocess.run(
            ["python3", str(DISPATCHER_SCRIPT)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        raw_stdout = (proc.stdout or "").strip()
        parsed = {}
        if raw_stdout:
            try:
                parsed = json.loads(raw_stdout)
            except Exception:
                parsed = {"raw_stdout": raw_stdout[:4000]}
        payload = {
            "status": "ok" if proc.returncode == 0 else "error",
            "dispatcher_exit_code": proc.returncode,
            "active_provider": parsed.get("active_provider"),
            "state_status": parsed.get("status"),
            "switch_reason": parsed.get("switch_reason"),
            "last_switch_at": parsed.get("last_switch_at"),
            "stage_provider_order": parsed.get("stage_provider_order"),
            "stderr_preview": (proc.stderr or "").strip()[:1000],
        }
        print(json.dumps(payload, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {
                    "status": "error",
                    "error": str(exc),
                },
                ensure_ascii=False,
            )
        )

    # Gate the agent wake-up: preflight should not spend an LLM turn.
    print(json.dumps({"wakeAgent": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
