#!/usr/bin/env python3
"""Deliver fresh editorial_chain or region blocks to Telegram without re-running collect."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

_HERMES = Path(__file__).resolve().parent.parent
_AGENT = _HERMES / "hermes-agent"
if str(_AGENT) not in sys.path:
    sys.path.insert(0, str(_AGENT))


def _apply_publish_env() -> None:
    sys.path.insert(0, str(_HERMES / "digest" / "scripts"))
    from digest_collect_env import apply_collect_env, _load_hermes_dotenv  # noqa: WPS433

    _load_hermes_dotenv()
    apply_collect_env("daily_full", mode=os.environ.get("HERMES_DIGEST_MODE", "daily"))


def _chat_id_from_job(job: dict) -> str:
    chat = "-1002470465572"
    for part in str(job.get("deliver") or "").split(","):
        part = part.strip()
        if part.startswith("telegram:") and part != "telegram":
            chat = part.split(":", 1)[1]
            break
    return chat


def _setup_telegram_bot_env(job: dict) -> None:
    os.environ.setdefault("DIGEST_TELEGRAM_BOT_TOKEN", os.environ.get("TELEGRAM_BOT_TOKEN", "").strip())
    os.environ.setdefault("DIGEST_TELEGRAM_CHAT_ID", _chat_id_from_job(job))


def _deliver_parts_via_bot_api(
    parts: list[str],
    *,
    prefix: str = "",
    idem_prefix: str = "digest",
    artifact_id: str | None = None,
    force: bool = False,
) -> int:
    """Send each non-empty part via digest_telegram_send.py (urllib Bot API)."""
    sys.path.insert(0, str(_HERMES / "digest" / "scripts"))
    from digest_telegram_bot_delivery import deliver_parts_via_bot_api  # noqa: WPS433

    stamped: list[str] = []
    for idx, part in enumerate(parts):
        if not part or not part.strip():
            continue
        text = (prefix + part) if idx == 0 and prefix else part
        stamped.append(text)
    sent, err = deliver_parts_via_bot_api(
        stamped,
        hermes_home=_HERMES,
        artifact_id=artifact_id,
        idem_prefix=idem_prefix,
        force=force,
    )
    if err:
        return 1
    return 0 if sent else 3


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Принудительная отправка (новый idempotency-key даже для того же выпуска)",
    )
    parser.add_argument(
        "--telegram-only",
        action="store_true",
        help="Только Telegram: не отправлять email после публикации в канал",
    )
    args = parser.parse_args()

    _apply_publish_env()

    from cron.digest_publish import (  # noqa: WPS433
        deliver_region_blocks_to_job,
        format_delivery_text,
        format_region_delivery_messages,
        load_blocks_for_subscriber_publish,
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
        blocks = load_blocks_for_subscriber_publish()
        if not blocks and args.force:
            blocks_path = _HERMES / "digest" / "runtime" / "digest_blocks_latest.json"
            if blocks_path.is_file():
                blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
        if blocks:
            sys.path.insert(0, str(_HERMES / "digest" / "scripts"))
            if os.environ.get("DIGEST_BLOCK_REGEN", "0").strip().lower() in ("1", "true", "yes", "on"):
                os.environ.setdefault("DIGEST_REGEN_PASS_LABEL", "publish")
                from digest_block_regen import run_block_regen  # noqa: WPS433

                run_block_regen(blocks)
                blocks_path = _HERMES / "digest" / "runtime" / "digest_blocks_latest.json"
                if blocks_path.is_file():
                    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))

            pre_check_raw = os.environ.get("DIGEST_PRE_PUBLISH_CHECK", "0").strip().lower()
            if pre_check_raw in ("1", "true", "yes", "on"):
                from digest_pre_publish_check import check_blocks_payload  # noqa: WPS433

                pre_report = check_blocks_payload(blocks)
                if not pre_report.get("passing"):
                    strict = os.environ.get("DIGEST_PUBLISH_GATE_STRICT", "0").strip().lower()
                    if strict in ("1", "true", "yes", "on"):
                        print(
                            "## DIGEST_PRE_PUBLISH_CHECK_FAILED "
                            + "; ".join(str(a) for a in (pre_report.get("alerts") or [])[:12]),
                            file=sys.stderr,
                        )
                        return 5

            gate_raw = os.environ.get("DIGEST_PUBLISH_GATE", "1").strip().lower()
            if gate_raw not in ("0", "false", "no", "off"):
                sys.path.insert(0, str(_HERMES / "digest" / "scripts"))
                from digest_publish_gate import (  # noqa: WPS433
                    apply_cron_gate_soft_degrade,
                    needs_cron_gate_soft_degrade,
                    validate_blocks_payload,
                )

                gate_ok, gate_errors = validate_blocks_payload(blocks)
                if not gate_ok or needs_cron_gate_soft_degrade(gate_errors):
                    soft_raw = os.environ.get("DIGEST_CRON_GATE_SOFT", "1").strip().lower()
                    if soft_raw in ("1", "true", "yes", "on"):
                        blocks, hard_errors = apply_cron_gate_soft_degrade(blocks, gate_errors)
                        if hard_errors:
                            print(
                                "## DIGEST_PUBLISH_GATE_FAILED "
                                + "; ".join(hard_errors),
                                file=sys.stderr,
                            )
                            return 5
                    elif not gate_ok:
                        print(
                            "## DIGEST_PUBLISH_GATE_FAILED "
                            + "; ".join(gate_errors),
                            file=sys.stderr,
                        )
                        return 5
            _setup_telegram_bot_env(job)
            parts: list[str] = []
            for body, sources in format_region_delivery_messages(blocks):
                if body.strip():
                    parts.append(body)
                if sources and sources.strip():
                    parts.append(sources)
            artifact_id = str(
                blocks.get("generated_at_utc")
                or (blocks.get("header") or {}).get("generated_at_utc")
                or ""
            ).strip() or None
            rc = _deliver_parts_via_bot_api(
                parts,
                prefix=prefix,
                idem_prefix="region-blocks",
                artifact_id=artifact_id,
                force=args.force,
            )
            if rc == 0:
                from cron.digest_publish import (  # noqa: WPS433
                    _deliver_email_digest_body,
                    record_region_blocks_publish,
                )
                from digest_publish_format import format_digest_email_body  # noqa: WPS433

                record_region_blocks_publish(job, blocks_payload=blocks)
                print(
                    f"## DIGEST_TELEGRAM_PUBLISHED ok=True region_blocks bot_api parts={len(parts)}",
                    flush=True,
                )
                if args.telegram_only:
                    print("## DIGEST_EMAIL_SKIPPED telegram_only=True", flush=True)
                    return 0
                email_body, email_sources = format_digest_email_body(blocks, hermes_home=_HERMES)
                combined = email_body
                if email_sources:
                    combined = f"{email_body}\n\n{email_sources}".strip()
                email_err = _deliver_email_digest_body(job, combined)
                if email_err:
                    print(f"## DIGEST_EMAIL_WARN {email_err}", flush=True)
                else:
                    print("## DIGEST_EMAIL_PUBLISHED ok=True", flush=True)
                return 0
            err, primary_ok = deliver_region_blocks_to_job(
                job,
                blocks_payload=blocks,
                skip_if_duplicate=False,
                force_telegram=args.force,
            )
            if primary_ok:
                n = len(format_region_delivery_messages(blocks))
                print(f"## DIGEST_TELEGRAM_PUBLISHED ok=True region_blocks messages={n}", flush=True)
                return 0
            print(f"region blocks delivery failed: bot_api rc={rc}; scheduler: {err}", file=sys.stderr)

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
        _setup_telegram_bot_env(job)
        parts = [deliver_body]
        if sources_msg:
            parts.append(sources_msg)
        rc = _deliver_parts_via_bot_api(parts, idem_prefix="editorial")
        if rc != 0:
            print(f"delivery failed: {err}; bot_api rc={rc}", file=sys.stderr)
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
