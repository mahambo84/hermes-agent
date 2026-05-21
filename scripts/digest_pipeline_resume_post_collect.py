#!/usr/bin/env python3
"""Resume digest pipeline after collect_sources artifacts are on disk."""

from __future__ import annotations

import os
import runpy
import subprocess
import sys
import time
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "digest" / "scripts"
_RUNTIME = Path(__file__).resolve().parent.parent / "digest" / "runtime"


def main() -> int:
    sys.path.insert(0, str(_SCRIPTS))
    from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: WPS433
    from digest_collect_daily_runner import orchestrator_completed_ok  # noqa: WPS433
    from digest_pipeline_lock import (  # noqa: WPS433
        EXIT_LOCKED,
        acquire_pipeline_lock,
        format_locked_message,
    )
    slot_label = os.environ.get("DIGEST_RESUME_SLOT", "17:30-resume")
    digest_mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    apply_collect_env("daily_full", mode="daily")
    apply_llm_selection_defaults()

    with acquire_pipeline_lock(digest_mode) as lock_acquired:
        if not lock_acquired:
            print(format_locked_message(slot_label=slot_label, mode=digest_mode), flush=True)
            return EXIT_LOCKED

        mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
        orch_argv = [
            sys.executable,
            str(_SCRIPTS / "digest_pipeline_orchestrator.py"),
            "--mode",
            mode,
            "--backend",
            os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
        ]
        resume_run_id = os.environ.get("DIGEST_PIPELINE_RESUME_RUN_ID", "").strip()
        if resume_run_id:
            orch_argv.extend(["--resume", resume_run_id])
            print(f"## DIGEST_RESUME_ORCHESTRATOR run_id={resume_run_id}", flush=True)
        else:
            print(f"## DIGEST_RESUME_ORCHESTRATOR slot={slot_label}", flush=True)
        orch_started = time.time()
        orch_proc = subprocess.run(orch_argv, check=False)
        print(f"## DIGEST_ORCHESTRATOR rc={orch_proc.returncode}", flush=True)
        if not orchestrator_completed_ok(since_epoch=orch_started):
            print("## DIGEST_RESUME_FAILED orchestrator incomplete", flush=True)
            return 2

        from digest_post_assemble import run_assemble_digest, run_post_assemble  # noqa: WPS433

        run_assemble_digest()
        cascade_rc, editorial_rc = run_post_assemble(mode=mode)
        if cascade_rc != 0 or editorial_rc != 0:
            print(
                f"## DIGEST_PIPELINE_DEGRADED slot={slot_label} "
                f"cascade_rc={cascade_rc} editorial_rc={editorial_rc}",
                flush=True,
            )
            return 2 if editorial_rc != 0 else cascade_rc
        print(f"## DIGEST_PIPELINE_COMPLETE slot={slot_label}", flush=True)
        publish_script = Path(__file__).resolve().parent / "digest_telegram_publish_direct.py"
        if publish_script.is_file():
            pub = subprocess.run([sys.executable, str(publish_script)], check=False)
            print(f"## DIGEST_TELEGRAM_PUBLISH rc={pub.returncode}", flush=True)
            return pub.returncode if pub.returncode != 0 else 0
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
