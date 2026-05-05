#!/usr/bin/env python3
"""Одноразовая интерактивная авторизация MTProto-сессии.

* Запускается ВРУЧНУЮ один раз: после ввода SMS/2FA создаётся
*   $TELEGRAM_SESSION_DIR/$SESSION_NAME.session файл.
* Cron-конвейер этот скрипт никогда не запускает — только агент/пользователь.
* Повторный запуск нужен только при ротации сессии (раз в 90 дней или при
  смене номера/устройства).

Запуск:
    /home/maksim/.hermes/hermes-agent/venv/bin/python \\
        /home/maksim/.hermes/digest/scripts/telegram_mtproto_login.py

Перед запуском убедитесь, что в .env заданы:
    TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_PHONE
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

DEFAULT_SESSION_NAME = "digest_user"


def _load_env(path: str = "/home/maksim/.hermes/.env") -> None:
    """Минимальный .env loader без зависимостей от python-dotenv."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session-name",
        default=DEFAULT_SESSION_NAME,
        help=f"Имя session-файла (default: {DEFAULT_SESSION_NAME})",
    )
    parser.add_argument(
        "--session-dir",
        default=None,
        help="Каталог для session (default: $TELEGRAM_SESSION_DIR)",
    )
    args = parser.parse_args()

    _load_env()

    api_id = int(os.environ.get("TELEGRAM_API_ID", "0") or 0)
    api_hash = os.environ.get("TELEGRAM_API_HASH", "")
    phone = os.environ.get("TELEGRAM_PHONE", "")
    session_dir = Path(
        args.session_dir
        or os.environ.get(
            "TELEGRAM_SESSION_DIR",
            "/home/maksim/.hermes/digest/runtime/tg_sessions",
        )
    )
    session_dir.mkdir(parents=True, exist_ok=True)
    try:
        session_dir.chmod(0o700)
    except OSError:
        pass

    # ! Все три обязательны.
    missing: list[str] = []
    if api_id <= 0:
        missing.append("TELEGRAM_API_ID")
    if not api_hash:
        missing.append("TELEGRAM_API_HASH")
    if not phone:
        missing.append("TELEGRAM_PHONE")
    if missing:
        print(
            "ОШИБКА: не заданы переменные окружения: "
            + ", ".join(missing)
            + "\nДобавьте их в /home/maksim/.hermes/.env и повторите.",
            file=sys.stderr,
        )
        return 2

    try:
        from pyrogram import Client  # type: ignore
    except ImportError:
        print(
            "ОШИБКА: pyrogram не установлен. "
            "Установите его в venv hermes-agent.",
            file=sys.stderr,
        )
        return 3

    print(f"* session_dir: {session_dir}")
    print(f"* session_name: {args.session_name}")
    print(f"* phone: {phone}")
    print(
        "\nСейчас Pyrogram запросит SMS-код, который придёт в Telegram.\n"
        "Если включена 2FA — затем введите облачный пароль.\n"
    )

    # * in_memory=False — сохраняет .session файл
    # * no_updates=True — не подписываемся на updates (мы только читаем)
    client = Client(
        name=args.session_name,
        api_id=api_id,
        api_hash=api_hash,
        phone_number=phone,
        workdir=str(session_dir),
        in_memory=False,
        no_updates=True,
    )

    with client:
        me = client.get_me()
        print("\n=== УСПЕХ ===")
        print(f"  user_id: {me.id}")
        print(f"  username: @{me.username or '<no-username>'}")
        print(f"  name: {me.first_name or ''} {me.last_name or ''}".rstrip())
        print(f"  phone: +{me.phone_number}")

    session_file = session_dir / f"{args.session_name}.session"
    try:
        session_file.chmod(0o600)
    except OSError:
        pass
    print(f"\n* session-файл сохранён: {session_file}")
    print("* Теперь cron-конвейер сможет читать Telegram-каналы через MTProto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
