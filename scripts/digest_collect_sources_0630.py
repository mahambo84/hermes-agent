#!/usr/bin/env python3
"""Профиль 06:30: максимальная полнота с контролем длительности."""

from __future__ import annotations

import os
import runpy
import subprocess
import sys


if __name__ == "__main__":
    # * Профиль 06:30 (полнота + умеренный контроль длительности).
    os.environ.setdefault("HERMES_LLM_SELECTION_ENABLED", "1")
    os.environ.setdefault("HERMES_DIGEST_ENABLE_EMBEDDING", "1")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_STAGE_SEC", "1200")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_SIZE", "8")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC", "150")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_RETRIES", "3")
    os.environ.setdefault("HERMES_HYBRID_INCLUDE_THRESHOLD", "2.5")
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    os.environ.setdefault("HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS", "2")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_TTL_DAYS", "7")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_MAX_NEW_PER_DAY", "80")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_REMOVE_AFTER_MISSES", "2")
    mode = os.environ.setdefault("HERMES_DIGEST_MODE", "daily")
    os.environ.setdefault("DIGEST_PIPELINE_BACKEND", "hermes_delegate")
    runpy.run_path("/home/maksim/.hermes/digest/scripts/collect_sources.py", run_name="__main__")
    subprocess.run(
        [
            sys.executable,
            "/home/maksim/.hermes/digest/scripts/digest_pipeline_orchestrator.py",
            "--mode",
            mode,
            "--backend",
            os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
        ],
        check=False,
    )
    runpy.run_path("/home/maksim/.hermes/digest/scripts/assemble_digest.py", run_name="__main__")
    if os.environ.get("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1").strip().lower() not in ("0", "false", "no", "off"):
        subprocess.run(
            [
                sys.executable,
                "/home/maksim/.hermes/digest/scripts/editorial_chain.py",
            ],
            check=False,
        )
