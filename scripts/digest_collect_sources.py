#!/usr/bin/env python3
"""
Обертка для cron: вызывает скрипт сбора контекста дайджеста.

По умолчанию (если в окружении не задано иное) включаются:
  HERMES_DIGEST_ENABLE_EMBEDDING=1 — векторный этап в collect_sources;
  DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1 — после assemble три LLM-вызова editorial_chain;
  DIGEST_PIPELINE_BACKEND=hermes_delegate — бэкенд оркестратора.
Выключение: явно выставить 0 / false / no / off для первых двух (см. код обёртки и editorial_chain.py).
"""

from __future__ import annotations

import os
import runpy
import subprocess
import sys


def _editorial_chain_runs() -> bool:
    """По умолчанию вкл.; выкл. только при 0/false/no/off (регистр не важен)."""
    v = os.environ.get("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


if __name__ == "__main__":
    os.environ.setdefault("HERMES_DIGEST_ENABLE_EMBEDDING", "1")
    os.environ.setdefault("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1")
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
        check=True,
    )
    runpy.run_path("/home/maksim/.hermes/digest/scripts/assemble_digest.py", run_name="__main__")
    if _editorial_chain_runs():
        subprocess.run(
            [
                sys.executable,
                "/home/maksim/.hermes/digest/scripts/editorial_chain.py",
            ],
            check=False,
        )
