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
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
TELEGRAM_OUTBOX_DIR = RUNTIME_DIR / "telegram_outbox"
DEFAULT_STATE_FILE = TELEGRAM_OUTBOX_DIR / "sent_keys.json"
DEFAULT_LOG_FILE = TELEGRAM_OUTBOX_DIR / "delivery.log"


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


def _load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return dict(default)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return dict(default)


def _save_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _append_log(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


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
    parser.add_argument("--idempotency-key", default=None, help="Ключ идемпотентности отправки")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE), help="JSON-файл истории отправленных ключей")
    parser.add_argument("--log-file", default=str(DEFAULT_LOG_FILE), help="JSONL-лог отправок")
    parser.add_argument("--retries", type=int, default=3, help="Число попыток отправки")
    parser.add_argument("--retry-backoff-sec", type=float, default=2.5, help="Базовая пауза между ретраями")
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
    state_path = Path(args.state_file)
    log_path = Path(args.log_file)
    state = _load_json(state_path, default={"sent": {}})
    sent_map = state.get("sent") if isinstance(state.get("sent"), dict) else {}
    idem_key = (args.idempotency_key or hashlib.sha1(text.encode("utf-8")).hexdigest()).strip()
    if idem_key and idem_key in sent_map:
        print(f"idempotent_skip: key={idem_key}")
        _append_log(log_path, {"ts_utc": datetime.now(timezone.utc).isoformat(), "status": "skipped", "idempotency_key": idem_key})
        return 0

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
    body = ""
    last_error = ""
    max_retries = max(1, int(args.retries))
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(url, data=payload, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            last_error = ""
            break
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:2000]
            last_error = f"HTTP {exc.code}: {err_body}"
            retryable = exc.code in (408, 425, 429, 500, 502, 503, 504)
            if retryable and attempt < max_retries:
                time.sleep(max(0.0, float(args.retry_backoff_sec) * attempt))
                continue
            print(last_error, file=sys.stderr)
            _append_log(log_path, {"ts_utc": datetime.now(timezone.utc).isoformat(), "status": "error", "idempotency_key": idem_key, "attempt": attempt, "error": last_error})
            return 4
        except urllib.error.URLError as exc:
            last_error = f"Сеть: {exc.reason}"
            if attempt < max_retries:
                time.sleep(max(0.0, float(args.retry_backoff_sec) * attempt))
                continue
            print(last_error, file=sys.stderr)
            _append_log(log_path, {"ts_utc": datetime.now(timezone.utc).isoformat(), "status": "error", "idempotency_key": idem_key, "attempt": attempt, "error": last_error})
            return 4

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        print(body[:2000])
        return 0
    if not data.get("ok"):
        print(json.dumps(data, ensure_ascii=False, indent=2)[:4000], file=sys.stderr)
        _append_log(log_path, {"ts_utc": datetime.now(timezone.utc).isoformat(), "status": "error", "idempotency_key": idem_key, "error": "telegram_api_not_ok"})
        return 4
    message_id = (data.get("result") or {}).get("message_id")
    sent_map[idem_key] = {
        "sent_at_utc": datetime.now(timezone.utc).isoformat(),
        "message_id": message_id,
        "chat_id": chat_id,
    }
    state["sent"] = sent_map
    _save_json(state_path, state)
    _append_log(log_path, {"ts_utc": datetime.now(timezone.utc).isoformat(), "status": "sent", "idempotency_key": idem_key, "message_id": message_id})
    print("ok: message_id=", message_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
