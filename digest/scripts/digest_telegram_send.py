#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Опциональная отправка готового текста дайджеста в Telegram (Bot API).

Не подменяет доставку Hermes-cron; для ручного шага после assemble/outbox.

Переменные окружения:
  DIGEST_TELEGRAM_BOT_TOKEN — токен бота (формат 123456:ABC...)
  DIGEST_TELEGRAM_CHAT_ID   — числовой id чата или @channelusername

Пример:
  python3 digest/scripts/digest_telegram_send.py --file digest/runtime/digest_draft_latest.json --field body_md
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def _read_text(path: str, field: str | None) -> str:
    raw = open(path, encoding="utf-8").read()
    if not field:
        return raw.strip()
    data = json.loads(raw)
    if field not in data:
        raise KeyError(f"нет поля {field!r} в JSON")
    val = data[field]
    if not isinstance(val, str):
        val = json.dumps(val, ensure_ascii=False)
    return val.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, help="Путь к .md/.txt или JSON с текстом")
    parser.add_argument(
        "--field",
        default=None,
        help="Ключ JSON для извлечения строки (если файл JSON); иначе весь файл как текст",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Только показать длину текста, без сети",
    )
    args = parser.parse_args()

    token = os.environ.get("DIGEST_TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("DIGEST_TELEGRAM_CHAT_ID", "").strip()
    if not args.dry_run and (not token or not chat_id):
        print("Задайте DIGEST_TELEGRAM_BOT_TOKEN и DIGEST_TELEGRAM_CHAT_ID", file=sys.stderr)
        return 2

    try:
        text = _read_text(args.file, args.field)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"Ошибка чтения: {exc}", file=sys.stderr)
        return 2

    if not text:
        print("Пустой текст, отправка отменена", file=sys.stderr)
        return 3

    if args.dry_run:
        print(f"dry-run: символов={len(text)}")
        return 0

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text[:4096],
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:2000]}", file=sys.stderr)
        return 4
    except urllib.error.URLError as exc:
        print(f"Сеть: {exc.reason}", file=sys.stderr)
        return 4

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        print(body[:2000])
        return 0
    if not data.get("ok"):
        print(json.dumps(data, ensure_ascii=False, indent=2)[:4000], file=sys.stderr)
        return 4
    print("ok: message_id=", (data.get("result") or {}).get("message_id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
