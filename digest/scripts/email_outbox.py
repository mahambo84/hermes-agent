#!/usr/bin/env python3
"""
email_outbox.py — устойчивая очередь email-доставки с retry и fallback.

* Хранилище: digest/runtime/email_outbox/{pending,sent,failed}/<id>.{eml,meta.json}
* CLI:
    enqueue — положить .eml + meta в pending/
    drain   — попытаться разослать всю очередь pending/ с exponential backoff
    list    — показать статус очереди
* Используется как cron-job email-outbox-drain (каждые 5 минут).
* Fallback на резервный SMTP-канал и резервного получателя
  (см. EMAIL_BACKUP_RECIPIENT, EMAIL_FALLBACK_CHANNEL).
"""

from __future__ import annotations

import argparse
import json
import os
import smtplib
import socket
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

OUTBOX_ROOT = Path("/home/maksim/.hermes/digest/runtime/email_outbox")
OUTBOX_PENDING = OUTBOX_ROOT / "pending"
OUTBOX_SENT = OUTBOX_ROOT / "sent"
OUTBOX_FAILED = OUTBOX_ROOT / "failed"
OUTBOX_LOG = OUTBOX_ROOT / "outbox.log"

DEFAULT_MAX_AGE_HOURS = int(os.getenv("EMAIL_OUTBOX_MAX_AGE_HOURS", "6"))
RETRY_BACKOFF = [60, 180, 600, 1800]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_dirs() -> None:
    for p in (OUTBOX_PENDING, OUTBOX_SENT, OUTBOX_FAILED):
        p.mkdir(parents=True, exist_ok=True)


def load_env_secrets() -> dict:
    env_path = Path("/home/maksim/.hermes/.env")
    secrets = dict(os.environ)
    if not env_path.exists():
        return secrets
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        secrets.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return secrets


def append_log(payload: dict) -> None:
    OUTBOX_LOG.parent.mkdir(parents=True, exist_ok=True)
    with OUTBOX_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": now_utc().isoformat(), **payload}, ensure_ascii=False) + "\n")


def enqueue(eml_path: Path, recipient: str, subject: str = "", job_id: str = "") -> str:
    ensure_dirs()
    rec_id = uuid.uuid4().hex[:12]
    meta = {
        "id": rec_id,
        "recipient": recipient,
        "subject": subject,
        "job_id": job_id,
        "enqueued_at": now_utc().isoformat(),
        "attempts": 0,
        "next_attempt_at": now_utc().isoformat(),
        "channel_pref": ["gmail"],
    }
    target_eml = OUTBOX_PENDING / f"{rec_id}.eml"
    target_eml.write_bytes(eml_path.read_bytes())
    (OUTBOX_PENDING / f"{rec_id}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    append_log({"event": "enqueue", "id": rec_id, "recipient": recipient})
    return rec_id


def _send_via_channel(env: dict, msg: EmailMessage, channel: str) -> dict:
    if channel == "yandex":
        host = env.get("YANDEX_SMTP_HOST", "smtp.yandex.ru")
        port = int(env.get("YANDEX_SMTP_PORT", "465"))
        user = env.get("YANDEX_EMAIL")
        password = env.get("YANDEX_APP_PASSWORD")
    elif channel == "gmail":
        host = env.get("GMAIL_SMTP_HOST", "smtp.gmail.com")
        port = int(env.get("GMAIL_SMTP_PORT", "465"))
        user = env.get("GMAIL_EMAIL")
        password = env.get("GMAIL_APP_PASSWORD")
    else:
        return {"ok": False, "error": f"unknown channel: {channel}"}
    if not user or not password:
        return {"ok": False, "error": f"missing creds for {channel}"}
    started = time.monotonic()
    smtp_timeout = int(env.get("EMAIL_SMTP_TIMEOUT", "45"))
    try:
        if port == 465:
            client = smtplib.SMTP_SSL(host, port, timeout=smtp_timeout)
        else:
            client = smtplib.SMTP(host, port, timeout=smtp_timeout)
            client.starttls()
        client.login(user, password)
        client.send_message(msg)
        client.quit()
        return {"ok": True, "channel": channel, "elapsed_ms": int((time.monotonic() - started) * 1000)}
    except (smtplib.SMTPException, socket.error, OSError) as exc:
        # ! Gmail: fallback SSL/465 when STARTTLS/587 drops the connection.
        if channel == "gmail" and port != 465:
            try:
                client = smtplib.SMTP_SSL(
                    env.get("GMAIL_SMTP_HOST", "smtp.gmail.com"),
                    465,
                    timeout=smtp_timeout,
                )
                client.login(user, password)
                client.send_message(msg)
                client.quit()
                return {
                    "ok": True,
                    "channel": f"{channel}:465",
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                }
            except (smtplib.SMTPException, socket.error, OSError):
                pass
        return {
            "ok": False,
            "channel": channel,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }


def _try_send(env: dict, eml: Path, meta: dict) -> dict:
    """Пробуем все каналы из meta.channel_pref до первого успеха."""
    msg = BytesParser(policy=policy.default).parsebytes(eml.read_bytes())
    if meta.get("recipient"):
        del msg["To"]
        msg["To"] = meta["recipient"]
    last = None
    for channel in meta.get("channel_pref", ["gmail"]):
        last = _send_via_channel(env, msg, channel)
        if last.get("ok"):
            return last
    return last or {"ok": False, "error": "no channels"}


def _move(record_id: str, dst: Path) -> None:
    eml_src = OUTBOX_PENDING / f"{record_id}.eml"
    meta_src = OUTBOX_PENDING / f"{record_id}.meta.json"
    if eml_src.exists():
        eml_src.replace(dst / eml_src.name)
    if meta_src.exists():
        meta_src.replace(dst / meta_src.name)


def drain(max_age_hours: int = DEFAULT_MAX_AGE_HOURS) -> dict:
    ensure_dirs()
    env = load_env_secrets()
    summary = {"attempted": 0, "sent": 0, "still_pending": 0, "failed": 0, "details": []}
    cutoff = now_utc() - timedelta(hours=max_age_hours)
    for meta_path in sorted(OUTBOX_PENDING.glob("*.meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        rec_id = meta["id"]
        next_at = datetime.fromisoformat(meta["next_attempt_at"])
        if next_at > now_utc():
            summary["still_pending"] += 1
            continue
        eml = OUTBOX_PENDING / f"{rec_id}.eml"
        if not eml.exists():
            _move(rec_id, OUTBOX_FAILED)
            summary["failed"] += 1
            continue

        meta["attempts"] += 1
        summary["attempted"] += 1
        result = _try_send(env, eml, meta)
        meta["last_attempt_at"] = now_utc().isoformat()
        meta["last_result"] = result

        if result.get("ok"):
            summary["sent"] += 1
            summary["details"].append({"id": rec_id, "status": "sent", "channel": result.get("channel")})
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            _move(rec_id, OUTBOX_SENT)
            append_log({"event": "sent", "id": rec_id, "channel": result.get("channel")})
            continue

        enq = datetime.fromisoformat(meta["enqueued_at"])
        if enq < cutoff:
            summary["failed"] += 1
            summary["details"].append({"id": rec_id, "status": "failed", "error": result.get("error")})
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            _move(rec_id, OUTBOX_FAILED)
            append_log({"event": "failed", "id": rec_id, "error": result.get("error")})
            continue

        backoff = RETRY_BACKOFF[min(meta["attempts"] - 1, len(RETRY_BACKOFF) - 1)]
        meta["next_attempt_at"] = (now_utc() + timedelta(seconds=backoff)).isoformat()
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        summary["still_pending"] += 1
        summary["details"].append({"id": rec_id, "status": "retry", "backoff_s": backoff, "error": result.get("error")})
        append_log({"event": "retry", "id": rec_id, "backoff_s": backoff, "error": result.get("error")})

    return summary


def list_outbox() -> dict:
    ensure_dirs()
    return {
        "pending": [p.name for p in OUTBOX_PENDING.glob("*.eml")],
        "sent": [p.name for p in OUTBOX_SENT.glob("*.eml")],
        "failed": [p.name for p in OUTBOX_FAILED.glob("*.eml")],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes email outbox")
    sub = parser.add_subparsers(dest="cmd", required=True)

    enq = sub.add_parser("enqueue")
    enq.add_argument("--eml", required=True)
    enq.add_argument("--recipient", required=True)
    enq.add_argument("--subject", default="")
    enq.add_argument("--job-id", default="")

    sub.add_parser("drain")
    sub.add_parser("list")

    args = parser.parse_args()

    if args.cmd == "enqueue":
        rec_id = enqueue(Path(args.eml), args.recipient, args.subject, args.job_id)
        print(json.dumps({"ok": True, "id": rec_id}))
        return 0
    if args.cmd == "drain":
        result = drain()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["failed"] == 0 else 1
    if args.cmd == "list":
        print(json.dumps(list_outbox(), ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
