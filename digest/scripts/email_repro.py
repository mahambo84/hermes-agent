#!/usr/bin/env python3
"""
email_repro.py — изолированный репродьюсер email-доставки дайджеста.

* Берёт последний digest_draft_latest.json + evidence_table_latest.json и
  формирует тот же MIME, что и продакшн доставка.
* Отправляет на 3 адреса параллельно: основной (mail.ru), резервный
  (Gmail из .env) и опциональный EMAIL_HOME_ADDRESS.
* Логирует размер, MIME-структуру, результат каждой отправки.

Идея H2: если на mail.ru fail, на Gmail success — спам-фильтр на стороне
mail.ru. Если фейл на всех — проблема исходящего канала.

Usage:
    email_repro.py [--draft PATH] [--targets a@x,b@y]
"""

from __future__ import annotations

import argparse
import json
import os
import smtplib
import socket
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

DRAFT_PATH = Path("/home/maksim/.hermes/digest/runtime/digest_draft_latest.json")
EVIDENCE_PATH = Path("/home/maksim/.hermes/digest/runtime/evidence_table_latest.json")
RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
LOG_PATH = RUNTIME_DIR / "email_repro_latest.json"


def load_env_secrets() -> dict:
    """Чтение .env-сегмента, не полагаясь на os.environ (cron не подгружает)."""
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


def build_mime(env: dict, draft: dict, recipient: str) -> EmailMessage:
    """Формируем production-style MIME (multipart/alternative)."""
    msg = EmailMessage()
    sender = env.get("YANDEX_EMAIL") or env.get("GMAIL_EMAIL") or "hermes-bot@localhost"
    msg["Subject"] = draft.get("subject") or "[Hermes Digest] Повтор отправки"
    msg["From"] = f"Hermes Bot <{sender}>"
    msg["To"] = recipient
    msg["Reply-To"] = env.get("EMAIL_HOME_ADDRESS", sender)
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg["List-Unsubscribe"] = f"<mailto:{sender}?subject=unsubscribe>"
    msg["MIME-Version"] = "1.0"

    body_text = draft.get("body_text") or draft.get("text") or "Empty digest body"
    msg.set_content(body_text, subtype="plain", charset="utf-8", cte="quoted-printable")

    body_html = draft.get("body_html")
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    return msg


def smtp_send(env: dict, msg: EmailMessage, channel: str = "yandex") -> dict:
    """Отправка через выбранный SMTP-канал. Возвращает диагностику."""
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
    try:
        if port == 465:
            client = smtplib.SMTP_SSL(host, port, timeout=20)
        else:
            client = smtplib.SMTP(host, port, timeout=20)
            client.starttls()
        client.login(user, password)
        result = client.send_message(msg)
        client.quit()
        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "ok": True,
            "channel": channel,
            "host": host,
            "port": port,
            "elapsed_ms": elapsed,
            "refused": result,
            "size_bytes": len(msg.as_bytes()),
        }
    except (smtplib.SMTPException, socket.error, OSError) as exc:
        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "ok": False,
            "channel": channel,
            "host": host,
            "port": port,
            "elapsed_ms": elapsed,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "size_bytes": len(msg.as_bytes()),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce email delivery in isolation")
    parser.add_argument("--draft", default=str(DRAFT_PATH))
    parser.add_argument("--targets", help="Comma-separated recipient list (overrides defaults)")
    parser.add_argument("--channel", default="yandex", choices=["yandex", "gmail"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    env = load_env_secrets()
    draft_path = Path(args.draft)
    if not draft_path.exists():
        print(f"[email_repro] draft not found: {draft_path}", file=sys.stderr)
        draft = {"subject": "[Hermes Digest] Smoke", "body_text": "smoke body"}
    else:
        try:
            draft = json.loads(draft_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"[email_repro] cannot parse draft: {exc}", file=sys.stderr)
            return 2

    if args.targets:
        targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    else:
        targets = []
        if env.get("EMAIL_PRIMARY_RECIPIENT"):
            targets.append(env["EMAIL_PRIMARY_RECIPIENT"])
        if env.get("GMAIL_EMAIL"):
            targets.append(env["GMAIL_EMAIL"])
        if env.get("EMAIL_HOME_ADDRESS"):
            targets.append(env["EMAIL_HOME_ADDRESS"])
    targets = list(dict.fromkeys(targets))

    results = []
    for recipient in targets:
        msg = build_mime(env, draft, recipient)
        meta = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "recipient": recipient,
            "subject": msg["Subject"],
            "size_bytes": len(msg.as_bytes()),
            "headers": {h: msg[h] for h in ("From", "To", "Reply-To", "Message-ID", "MIME-Version", "List-Unsubscribe")},
        }
        if args.dry_run:
            meta["send_result"] = {"ok": True, "dry_run": True}
        else:
            meta["send_result"] = smtp_send(env, msg, channel=args.channel)
        results.append(meta)

    payload = {
        "channel": args.channel,
        "targets": targets,
        "draft_path": str(draft_path),
        "results": results,
        "dry_run": args.dry_run,
    }
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if all(r["send_result"].get("ok") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
