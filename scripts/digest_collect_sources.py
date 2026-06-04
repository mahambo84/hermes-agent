#!/usr/bin/env python3
"""
Обертка для cron / ручной on-demand сводки: operational catalog (без websites).

Вызывает collect_sources → orchestrator → assemble → editorial_chain.
"""

from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "digest" / "scripts"
sys.path.insert(0, str(_SCRIPTS))
from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: E402


if __name__ == "__main__":
    sources = apply_collect_env("daily_ondemand", mode="daily")
    apply_llm_selection_defaults()
    print(f"## DIGEST_SOURCES_CATALOG path={sources} profile=daily_ondemand", flush=True)
    runpy.run_path(str(_SCRIPTS / "collect_sources.py"), run_name="__main__")
    mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    subprocess.run(
        [
            sys.executable,
            str(_SCRIPTS / "digest_pipeline_orchestrator.py"),
            "--mode",
            mode,
            "--backend",
            os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
        ],
        check=True,
    )
    from digest_post_assemble import run_assemble_digest, run_post_assemble  # noqa: E402

    run_assemble_digest()
    mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    primary_rc, editorial_rc = run_post_assemble(mode=mode)
    if primary_rc != 0 or editorial_rc != 0:
        print(
            f"## DIGEST_PIPELINE_DEGRADED primary_rc={primary_rc} editorial_rc={editorial_rc}",
            flush=True,
        )
        raise SystemExit(2 if primary_rc != 0 else editorial_rc)

    print("## DIGEST_PIPELINE_COMPLETE profile=daily_ondemand", flush=True)
    from digest_collect_daily_runner import (  # noqa: E402
        _publish_after_pipeline_enabled,
        _run_telegram_publish_after_pipeline,
    )

    if _publish_after_pipeline_enabled():
        pub_rc = _run_telegram_publish_after_pipeline()
        print(f"## DIGEST_TELEGRAM_PUBLISH_AFTER_PIPELINE rc={pub_rc}", flush=True)
        raise SystemExit(pub_rc if pub_rc else 0)
