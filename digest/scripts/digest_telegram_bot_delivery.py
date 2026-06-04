#!/usr/bin/env python3
"""Send digest parts via Telegram Bot API (used by cron publish and manual scripts)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path


def telegram_bot_api_enabled() -> bool:
    raw = os.environ.get("DIGEST_TELEGRAM_BOT_API", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def deliver_parts_via_bot_api(
    parts: list[str],
    *,
    hermes_home: Path,
    artifact_id: str | None = None,
    idem_prefix: str = "region-blocks",
    force: bool = False,
    sleep_sec: float = 1.0,
    start_index: int = 0,
) -> tuple[int, str | None]:
    """
    Send non-empty parts sequentially. Returns (sent_count, error_or_none).
    Stops on first hard failure. ``start_index`` resumes a partial chain.
    """
    tmpdir = hermes_home / "digest" / "runtime" / "telegram_publish_parts"
    tmpdir.mkdir(parents=True, exist_ok=True)
    sent = max(0, int(start_index))
    stamp = artifact_id or str(int(time.time()))
    send_script = hermes_home / "digest" / "scripts" / "digest_telegram_send.py"
    for idx, part in enumerate(parts):
        if idx < start_index:
            continue
        if not part or not part.strip():
            continue
        path = tmpdir / f"{idem_prefix}_{stamp}_{idx}.txt"
        path.write_text(part, encoding="utf-8")
        key = f"{idem_prefix}-{stamp}-{idx}"
        proc = subprocess.run(
            [
                sys.executable,
                str(send_script),
                "--file",
                str(path),
                "--idempotency-key",
                key,
            ],
            cwd=str(hermes_home),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            check=False,
        )
        combined = f"{proc.stdout or ''}{proc.stderr or ''}"
        if "idempotent_skip" in combined:
            print(
                f"WARN telegram publish skipped duplicate part {idx} key={key}",
                file=sys.stderr,
            )
        if proc.returncode != 0:
            return idx, f"telegram_bot_api part {idx} rc={proc.returncode}"
        sent = idx + 1
        if sleep_sec > 0:
            time.sleep(sleep_sec)
    return len(parts), None
