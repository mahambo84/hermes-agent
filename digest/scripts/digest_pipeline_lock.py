#!/usr/bin/env python3
"""Cross-process flock for digest pipeline (Hermes prerun + email cron wrapper)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

LOCK_MARKER = "## DIGEST_PIPELINE_LOCKED"
# * Same semantics as run_digest_pipeline.sh: skip without treating as pipeline failure.
EXIT_LOCKED = 0


def lock_enabled() -> bool:
    raw = os.getenv("HERMES_DIGEST_PIPELINE_LOCK", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def resolve_lock_path(mode: str | None = None) -> Path:
    digest_mode = (mode or os.getenv("HERMES_DIGEST_MODE", "daily") or "daily").strip().lower()
    if digest_mode not in {"daily", "weekly"}:
        digest_mode = "daily"
    home = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
    return home / "digest" / "runtime" / "locks" / f"digest_pipeline_{digest_mode}.lock"


@contextmanager
def acquire_pipeline_lock(mode: str | None = None) -> Iterator[bool]:
    """Yield True if lock acquired; False if another run holds it."""
    if not lock_enabled():
        yield True
        return

    lock_path = resolve_lock_path(mode)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "w", encoding="utf-8")  # noqa: SIM115
    acquired = False
    try:
        import fcntl

        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
            handle.write(f"pid={os.getpid()}\n")
            handle.flush()
            yield True
        except BlockingIOError:
            yield False
    finally:
        if acquired:
            try:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def format_locked_message(*, slot_label: str, mode: str | None = None) -> str:
    digest_mode = mode or os.getenv("HERMES_DIGEST_MODE", "daily")
    return (
        f"{LOCK_MARKER} previous digest pipeline run still in progress; "
        f"mode={digest_mode} slot={slot_label}"
    )
