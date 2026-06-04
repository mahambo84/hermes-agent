#!/usr/bin/env python3
"""Утренний догон: assemble + region blocks без повторного collect/orchestrator."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
SCRIPTS = HERMES / "digest" / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.chdir(HERMES)

from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: E402
from digest_pipeline_lock import (  # noqa: E402
    EXIT_LOCKED,
    acquire_pipeline_lock,
    format_locked_message,
)


def main() -> int:
    slot = os.environ.get("DIGEST_RERUN_SLOT", "05:30-rerun-assemble-only")
    print(f"## MORNING_RERUN slot={slot} started={time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())}", flush=True)
    print("## SKIP collect_sources — evidence свежий, assessments уже на диске", flush=True)
    print("## SKIP orchestrator — прогон 2026-06-01 завершён (24/26)", flush=True)

    apply_collect_env("daily_full", mode="daily")
    apply_llm_selection_defaults()

    with acquire_pipeline_lock("daily") as lock_ok:
        if not lock_ok:
            print(format_locked_message(slot_label=slot, mode="daily"), flush=True)
            return EXIT_LOCKED

        from digest_post_assemble import run_assemble_digest, run_post_assemble  # noqa: WPS433

        print("## STAGE assemble_digest START", flush=True)
        run_assemble_digest()
        print("## STAGE assemble_digest DONE", flush=True)
        print("## STAGE post_assemble (blocks) START", flush=True)
        primary_rc, editorial_rc = run_post_assemble(mode="daily")
        print(
            f"## STAGE post_assemble DONE primary_rc={primary_rc} editorial_rc={editorial_rc}",
            flush=True,
        )
        if primary_rc != 0 or editorial_rc != 0:
            print(
                f"## MORNING_RERUN_DEGRADED primary_rc={primary_rc} editorial_rc={editorial_rc}",
                flush=True,
            )
            return 2 if primary_rc != 0 else editorial_rc
        print(f"## MORNING_RERUN_COMPLETE slot={slot}", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
