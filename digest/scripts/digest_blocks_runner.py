#!/usr/bin/env python3
"""Subprocess runner for digest_blocks_assembly.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SCRIPTS_DIR.parent / "runtime"
BLOCKS_SCRIPT = SCRIPTS_DIR / "digest_blocks_assembly.py"
LAST_RUN_FILE = RUNTIME_DIR / "digest_blocks_last_run.json"


def blocks_assembly_enabled() -> bool:
    from digest_blocks_assembly import region_blocks_enabled  # noqa: WPS433

    return region_blocks_enabled()


def blocks_timeout_sec() -> int:
    raw = os.environ.get("DIGEST_BLOCKS_ASSEMBLY_TIMEOUT_SEC", os.environ.get("DIGEST_ASSEMBLY_STAGE_TIMEOUT_SEC", "3600"))
    try:
        return max(120, int(str(raw).strip()))
    except ValueError:
        return 3600


def run_blocks_assembly_subprocess(*, mode: str | None = None) -> int:
    if not blocks_assembly_enabled():
        return 0
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(BLOCKS_SCRIPT)]
    if mode:
        cmd.extend(["--mode", mode])
    timeout = blocks_timeout_sec()
    started = datetime.now(timezone.utc).isoformat()
    record: dict = {"started_at_utc": started, "timeout_sec": timeout, "cmd": cmd}
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(SCRIPTS_DIR.parent.parent),
            env=os.environ.copy(),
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
        LAST_RUN_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        if exc.stdout:
            print(exc.stdout, end="" if str(exc.stdout).endswith("\n") else "\n", flush=True)
        return 124
