#!/usr/bin/env python3
"""Wait for digest collect pipeline exit, then publish region blocks via Bot API."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_LOG = HERMES_HOME / "logs" / "digest_publish_after_pipeline.log"
PUBLISH_SCRIPT = HERMES_HOME / "scripts" / "digest_telegram_publish_direct.py"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_for_pid(pid: int, *, poll_sec: float = 30.0) -> None:
    """Block until ``pid`` is no longer running."""
    while _pid_alive(pid):
        time.sleep(poll_sec)


def run_publish(*, force: bool, log_path: Path) -> int:
    """Invoke digest_telegram_publish_direct (loads .env via Python dotenv)."""
    sys.path.insert(0, str(HERMES_HOME / "digest" / "scripts"))
    from digest_collect_env import _load_hermes_dotenv  # noqa: WPS433

    _load_hermes_dotenv()
    os.environ.setdefault("HERMES_HOME", str(HERMES_HOME))
    os.environ.setdefault("DIGEST_TELEGRAM_BOT_API", "1")
    os.environ.setdefault("DIGEST_PUBLISH_BY_REGION", "1")

    argv = [sys.executable, str(PUBLISH_SCRIPT)]
    if force:
        argv.append("--force")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_out:
        log_out.write(
            f"\n## DIGEST_PUBLISH_AFTER_PIPELINE started={time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())}\n"
        )
        log_out.flush()
        proc = subprocess.run(
            argv,
            cwd=str(HERMES_HOME),
            env=os.environ.copy(),
            stdout=log_out,
            stderr=subprocess.STDOUT,
            check=False,
        )
    return int(proc.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pid",
        type=int,
        required=True,
        help="PID процесса digest_collect_sources_*.py (не оболочки nohup)",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=DEFAULT_LOG,
        help="Файл лога публикации",
    )
    parser.add_argument(
        "--poll-sec",
        type=float,
        default=30.0,
        help="Интервал опроса PID (сек)",
    )
    parser.add_argument(
        "--no-force",
        action="store_true",
        help="Не передавать --force в publish (идемпотентность по артефакту)",
    )
    args = parser.parse_args()

    if not PUBLISH_SCRIPT.is_file():
        print(f"publish script not found: {PUBLISH_SCRIPT}", file=sys.stderr)
        return 2

    print(f"## waiting for pipeline pid={args.pid}", flush=True)
    wait_for_pid(args.pid, poll_sec=args.poll_sec)
    print(f"## pipeline pid={args.pid} finished, starting publish", flush=True)

    rc = run_publish(force=not args.no_force, log_path=args.log)
    print(f"## DIGEST_PUBLISH_AFTER_PIPELINE exit={rc}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
