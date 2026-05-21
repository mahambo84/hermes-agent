#!/usr/bin/env python3
"""Deliver fresh editorial_chain or region blocks to Telegram without re-running collect."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_HERMES = Path(__file__).resolve().parent.parent
_AGENT = _HERMES / "hermes-agent"
if str(_AGENT) not in sys.path:
    sys.path.insert(0, str(_AGENT))


def main() -> int:
    from cron.digest_publish import (  # noqa: WPS433
        deliver_region_blocks_to_job,
        format_delivery_text,
        load_blocks_if_fresh,
        load_editorial_for_direct_delivery,
        region_blocks_publish_enabled,
    )
    from cron.scheduler import _deliver_result  # noqa: WPS433

    jobs_path = _HERMES / "cron" / "jobs.json"
    jobs = json.loads(jobs_path.read_text(encoding="utf-8")).get("jobs") or []
    job = next(
        (j for j in jobs if j.get("id") in ("80e6e9a1e0ba", "98f607388167")),
        None,
    )
    if not job:
        print("job 98f607388167 not found", file=sys.stderr)
        return 2

    prefix = os.environ.get("DIGEST_PUBLISH_PREFIX", "").strip()
    if prefix:
        prefix = prefix.rstrip() + "\n\n"

    if region_blocks_publish_enabled():
        blocks = load_blocks_if_fresh()
        if blocks:
            err = deliver_region_blocks_to_job(job, blocks_payload=blocks)
            if not err:
                n = len(blocks.get("blocks") or []) + 2
                print(f"## DIGEST_TELEGRAM_PUBLISHED ok=True region_blocks messages~={n}", flush=True)
                return 0
            print(f"region blocks delivery failed: {err}", file=sys.stderr)

    raw = load_editorial_for_direct_delivery()
    if not raw:
        editorial_path = _HERMES / "digest" / "runtime" / "editorial_chain_latest.json"
        try:
            data = json.loads(editorial_path.read_text(encoding="utf-8"))
            raw = str(data.get("final_text") or "").strip()
        except (json.JSONDecodeError, OSError):
            raw = ""
    if not raw or not raw.strip().startswith("ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"):
        print("no fresh digest text (blocks or editorial)", file=sys.stderr)
        return 2

    body, sources_msg = format_delivery_text(raw)
    deliver_body = prefix + body

    err = _deliver_result(job, deliver_body)
    if sources_msg and not err:
        src_err = _deliver_result(job, sources_msg)
        if src_err:
            err = f"{err or ''}; sources: {src_err}".strip("; ")

    if err:
        sys.path.insert(0, str(_HERMES / "digest" / "scripts"))
        from digest_collect_env import _load_hermes_dotenv  # noqa: WPS433

        _load_hermes_dotenv()
        os.environ.setdefault("DIGEST_TELEGRAM_BOT_TOKEN", os.environ.get("TELEGRAM_BOT_TOKEN", "").strip())
        chat = "-1002470465572"
        for part in str(job.get("deliver") or "").split(","):
            part = part.strip()
            if part.startswith("telegram:") and part != "telegram":
                chat = part.split(":", 1)[1]
                break
        os.environ.setdefault("DIGEST_TELEGRAM_CHAT_ID", chat)
        tmp = _HERMES / "digest/runtime/telegram_publish_body.txt"
        tmp.write_text(deliver_body + ("\n\n" + sources_msg if sources_msg else ""), encoding="utf-8")
        import subprocess

        pub = subprocess.run(
            [sys.executable, str(_HERMES / "digest/scripts/digest_telegram_send.py"), "--file", str(tmp)],
            cwd=str(_HERMES),
            env=os.environ.copy(),
            check=False,
        )
        if pub.returncode != 0:
            print(f"delivery failed: {err}; bot_api rc={pub.returncode}", file=sys.stderr)
            return 1

    print(
        "## DIGEST_TELEGRAM_PUBLISHED ok=True body_chars={} sources_chars={}".format(
            len(deliver_body), len(sources_msg or "")
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
