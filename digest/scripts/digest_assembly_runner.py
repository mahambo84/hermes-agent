#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Subprocess runner for digest_assembly_cascade.py with timeout and last-run logging."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SCRIPTS_DIR.parent / "runtime"
ASSEMBLY_SCRIPT = SCRIPTS_DIR / "digest_assembly_cascade.py"
LAST_RUN_FILE = RUNTIME_DIR / "digest_assembly_last_run.json"


def assembly_cascade_enabled() -> bool:
    from digest_assembly_cascade import assembly_cascade_enabled as _enabled

    return _enabled()


def assembly_cascade_timeout_sec() -> int:
    raw = os.environ.get("DIGEST_ASSEMBLY_CASCADE_TIMEOUT_SEC", "3600").strip()
    try:
        return max(120, int(raw))
    except ValueError:
        return 3600


def run_assembly_cascade_subprocess(
    *,
    mode: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> int:
    """Run digest_assembly_cascade.py; write digest_assembly_last_run.json; return exit code."""
    if not assembly_cascade_enabled():
        return 0

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    cmd = [py, str(ASSEMBLY_SCRIPT)]
    if mode:
        cmd.extend(["--mode", mode])
    timeout = assembly_cascade_timeout_sec()
    env = {**os.environ, **(extra_env or {})}
    started = datetime.now(timezone.utc).isoformat()
    record: dict = {
        "started_at_utc": started,
        "timeout_sec": timeout,
        "cmd": cmd,
    }
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(SCRIPTS_DIR.parent.parent),
            env=env,
        )
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        record["returncode"] = proc.returncode
        record["stdout_tail"] = (proc.stdout or "")[-4000:]
        record["stderr_tail"] = (proc.stderr or "")[-2000:]
        LAST_RUN_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        if proc.stdout:
            print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n", flush=True)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr, end="" if proc.stderr.endswith("\n") else "\n", flush=True)
        return int(proc.returncode)
    except subprocess.TimeoutExpired as exc:
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        record["returncode"] = 124
        record["error"] = f"timeout_after_{timeout}s"
        record["stdout_tail"] = (exc.stdout or "")[-2000:] if exc.stdout else ""
        record["stderr_tail"] = (exc.stderr or "")[-2000:] if exc.stderr else ""
        LAST_RUN_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"digest_assembly_cascade timeout after {timeout}s", file=sys.stderr)
        return 124


if __name__ == "__main__":
    raise SystemExit(run_assembly_cascade_subprocess())
