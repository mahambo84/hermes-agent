#!/usr/bin/env python3
"""Terminate stale digest/orchestrator/delegate worker processes (use with care)."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
from typing import Iterable

MATCH_TOKENS = (
    "digest_pipeline_orchestrator.py",
    "digest_collect_sources",
    "digest_collect_daily_runner",
    "collect_sources.py",
    "delegate_profile_worker.py",
)


def _iter_matching_pids() -> Iterable[tuple[int, str]]:
    out = subprocess.run(["ps", "aux"], capture_output=True, text=True, timeout=10)
    for line in (out.stdout or "").splitlines():
        if "grep" in line or "digest_reap_workers" in line:
            continue
        if not any(token in line for token in MATCH_TOKENS):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        yield pid, parts[1].strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Reap digest pipeline worker processes")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List matching processes without sending signals",
    )
    parser.add_argument(
        "--signal",
        default="TERM",
        choices=("TERM", "KILL"),
        help="Signal to send when not dry-run",
    )
    args = parser.parse_args()

    matches = list(_iter_matching_pids())
    if not matches:
        print("No matching digest worker processes found.")
        return 0

    for pid, cmd in matches:
        if args.dry_run:
            print(f"would signal {args.signal} pid={pid} {cmd[:120]}")
            continue
        sig = signal.SIGKILL if args.signal == "KILL" else signal.SIGTERM
        try:
            os.kill(pid, sig)
            print(f"sent {args.signal} to pid={pid}")
        except ProcessLookupError:
            print(f"pid={pid} already gone")
        except PermissionError as exc:
            print(f"permission denied pid={pid}: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
