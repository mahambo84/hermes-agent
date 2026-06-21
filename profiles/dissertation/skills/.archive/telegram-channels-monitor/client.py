#!/usr/bin/env python3
"""
Клиент Telegram с явным жизненным циклом start/stop.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pyrogram import Client


class TelegramClientManager:
    def __init__(self, session_file: Path):
        self.session_file = session_file
        self.client: Optional[Client] = None

    async def __aenter__(self) -> Client:
        load_dotenv()
        api_id = os.getenv("TELEGRAM_API_ID")
        api_hash = os.getenv("TELEGRAM_API_HASH")

        if not api_id or not api_hash:
            raise RuntimeError("Переменные TELEGRAM_API_ID и/или TELEGRAM_API_HASH не заданы.")

        if not self.session_file.exists():
            raise RuntimeError(f"Сессионный файл не найден: {self.session_file}")

        self.client = Client(
            name=self.session_file.stem,
            api_id=int(api_id),
            api_hash=api_hash,
            workdir=str(self.session_file.parent),
            in_memory=False,
            no_updates=True,
        )
        await self.client.start()
        return self.client

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self.client is not None:
            await self.client.stop()
            self.client = None
