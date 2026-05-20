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
    runpy.run_path(str(_SCRIPTS / "assemble_digest.py"), run_name="__main__")
    from digest_assembly_runner import run_assembly_cascade_subprocess  # noqa: E402
    from digest_editorial_runner import run_editorial_chain_subprocess  # noqa: E402

    mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    run_assembly_cascade_subprocess(mode=mode)
    run_editorial_chain_subprocess()
