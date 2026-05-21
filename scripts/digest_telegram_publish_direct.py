#!/usr/bin/env python3
"""Deliver fresh editorial_chain to Telegram without re-running collect."""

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
        format_delivery_text,
        load_editorial_for_direct_delivery,
    )
    from cron.scheduler import _deliver_result  # noqa: WPS433

    jobs_path = _HERMES / "cron" / "jobs.json"
    jobs = json.loads(jobs_path.read_text(encoding="utf-8")).get("jobs") or []
    job = next((j for j in jobs if j.get("id") == "98f607388167"), None)
    if not job:
        print("job 98f607388167 not found", file=sys.stderr)
        return 2

    raw = load_editorial_for_direct_delivery()
    if not raw:
        editorial_path = _HERMES / "digest" / "runtime" / "editorial_chain_latest.json"
        try:
            data = json.loads(editorial_path.read_text(encoding="utf-8"))
            raw = str(data.get("final_text") or "").strip()
        except (json.JSONDecodeError, OSError):
            raw = ""
    if not raw or "[1]" not in raw:
        print("no editorial with [N] markers", file=sys.stderr)
        return 2

    body, sources_msg = format_delivery_text(raw)
    prefix = os.environ.get("DIGEST_PUBLISH_PREFIX", "").strip()
    if prefix:
        prefix = prefix.rstrip() + "\n\n"
    content = prefix + body if not sources_msg else f"{prefix}{body}\n\n{sources_msg}"

    err = _deliver_result(job, content)
    if err:
        print(f"delivery failed: {err}", file=sys.stderr)
        return 1

    print("## DIGEST_TELEGRAM_PUBLISHED ok=True chars={}".format(len(content)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
