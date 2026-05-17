#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Subprocess runner for editorial_chain.py with timeout and last-run logging."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
EDITORIAL_SCRIPT = SCRIPTS_DIR / "editorial_chain.py"
LAST_RUN_FILE = RUNTIME_DIR / "editorial_chain_last_run.json"


def editorial_chain_enabled() -> bool:
    v = os.environ.get("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def editorial_chain_timeout_sec() -> int:
    raw = os.environ.get("DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC", "1800").strip()
    try:
        return max(120, int(raw))
    except ValueError:
        return 1800


def run_editorial_chain_subprocess(
    *,
    python: str | None = None,
    check: bool = False,
) -> int:
    """Run editorial_chain.py; write editorial_chain_last_run.json; return exit code."""
    if not editorial_chain_enabled():
        return 0
    if not EDITORIAL_SCRIPT.is_file():
        return 1

    py = python or sys.executable
    timeout = editorial_chain_timeout_sec()
    started = time.monotonic()
    record: dict = {
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "timeout_sec": timeout,
        "script": str(EDITORIAL_SCRIPT),
    }
    try:
        proc = subprocess.run(
            [py, str(EDITORIAL_SCRIPT)],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(DIGEST_ROOT.parent),
        )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        record.update(
            {
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "returncode": proc.returncode,
                "elapsed_ms": elapsed_ms,
                "timed_out": False,
                "stdout_tail": (proc.stdout or "")[-4000:],
                "stderr_tail": (proc.stderr or "")[-4000:],
            }
        )
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        LAST_RUN_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, proc.args, proc.stdout, proc.stderr)
        return int(proc.returncode)
    except subprocess.TimeoutExpired as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        record.update(
            {
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "returncode": -1,
                "elapsed_ms": elapsed_ms,
                "timed_out": True,
                "stderr_tail": str(exc)[:2000],
            }
        )
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        LAST_RUN_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return -1
