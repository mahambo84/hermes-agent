#!/usr/bin/env python3
"""Удаление сообщений дайджеста из Telegram по artifact_id из sent_keys.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RUNTIME_DIR = Path(__file__).resolve().parents[1] / "runtime"
DEFAULT_STATE_FILE = RUNTIME_DIR / "telegram_outbox" / "sent_keys.json"
DEFAULT_LOG_FILE = RUNTIME_DIR / "telegram_outbox" / "delete.log"


def _load_state(path: Path) -> dict:
    if not path.is_file():
        return {"sent": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"sent": {}}
    except (json.JSONDecodeError, OSError):
        return {"sent": {}}


def _save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _append_log(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _matching_keys(sent: dict, *, artifact_id: str, prefix: str) -> list[str]:
    needle = f"{prefix}-{artifact_id}-"
    keys = [k for k in sent if isinstance(k, str) and k.startswith(needle)]

    def _part_index(key: str) -> int:
        tail = key[len(needle) :]
        try:
            return int(tail)
        except ValueError:
            return 10**9

    return sorted(keys, key=_part_index)


def _delete_message(*, token: str, chat_id: str, message_id: int) -> tuple[bool, str]:
    url = f"https://api.telegram.org/bot{token}/deleteMessage"
    payload = urllib.parse.urlencode(
        {"chat_id": chat_id, "message_id": str(message_id)}
    ).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:2000]
        return False, f"HTTP {exc.code}: {err_body}"
    except urllib.error.URLError as exc:
        return False, f"network: {exc.reason}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False, f"invalid_json: {body[:500]}"
    if not data.get("ok"):
        return False, json.dumps(data, ensure_ascii=False)[:500]
    return True, ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact-id",
        required=True,
        help="generated_at_utc выпуска, напр. 2026-06-09T06:59:19.645295+00:00",
    )
    parser.add_argument(
        "--prefix",
        default="region-blocks",
        help="Префикс idempotency-key (по умолчанию region-blocks)",
    )
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--log-file", default=str(DEFAULT_LOG_FILE))
    parser.add_argument("--sleep-sec", type=float, default=0.5)
    parser.add_argument("--dry-run", action="store_true", help="Только список message_id")
    args = parser.parse_args()

    token = os.environ.get("DIGEST_TELEGRAM_BOT_TOKEN", "").strip() or os.environ.get(
        "TELEGRAM_BOT_TOKEN", ""
    ).strip()
    default_chat = os.environ.get("DIGEST_TELEGRAM_CHAT_ID", "").strip() or "-1002470465572"

    state_path = Path(args.state_file)
    log_path = Path(args.log_file)
    state = _load_state(state_path)
    sent = state.get("sent") if isinstance(state.get("sent"), dict) else {}
    keys = _matching_keys(sent, artifact_id=args.artifact_id.strip(), prefix=args.prefix.strip())
    if not keys:
        print(f"Нет ключей для artifact_id={args.artifact_id!r}", file=sys.stderr)
        return 1

    deleted = 0
    failed = 0
    for key in keys:
        entry = sent.get(key) if isinstance(sent.get(key), dict) else {}
        message_id = entry.get("message_id")
        chat_id = str(entry.get("chat_id") or default_chat).strip()
        if message_id is None:
            print(f"SKIP {key}: нет message_id", file=sys.stderr)
            failed += 1
            continue
        if args.dry_run:
            print(f"DRY-RUN delete chat_id={chat_id} message_id={message_id} key={key}")
            deleted += 1
            continue
        if not token:
            print("Задайте DIGEST_TELEGRAM_BOT_TOKEN или TELEGRAM_BOT_TOKEN", file=sys.stderr)
            return 2
        ok, err = _delete_message(token=token, chat_id=chat_id, message_id=int(message_id))
        if ok:
            deleted += 1
            entry["deleted_at_utc"] = datetime.now(timezone.utc).isoformat()
            sent[key] = entry
            print(f"OK deleted message_id={message_id} key={key}")
            _append_log(
                log_path,
                {
                    "ts_utc": datetime.now(timezone.utc).isoformat(),
                    "status": "deleted",
                    "idempotency_key": key,
                    "message_id": message_id,
                    "chat_id": chat_id,
                },
            )
        else:
            failed += 1
            print(f"FAIL message_id={message_id} key={key}: {err}", file=sys.stderr)
            _append_log(
                log_path,
                {
                    "ts_utc": datetime.now(timezone.utc).isoformat(),
                    "status": "error",
                    "idempotency_key": key,
                    "message_id": message_id,
                    "error": err,
                },
            )
        if args.sleep_sec > 0:
            time.sleep(args.sleep_sec)

    if not args.dry_run:
        state["sent"] = sent
        _save_state(state_path, state)

    print(f"## TELEGRAM_DELETE done deleted={deleted} failed={failed} total={len(keys)}")
    return 0 if failed == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
