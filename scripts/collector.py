#!/usr/bin/env python3
"""
Сбор данных из Telegram: каналы и история сообщений.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import Any

from pyrogram.errors import ChannelPrivate, FloodWait, UsernameNotOccupied


@dataclass(frozen=True)
class ChannelTarget:
    username: str
    title: str
    is_supergroup: bool


@dataclass(frozen=True)
class HistoryFetchResult:
    messages: list[Any]
    status: str
    retries: int
    flood_wait_count: int
    last_error: str


class GlobalRateLimiter:
    def __init__(self, requests_per_minute: int) -> None:
        self._requests_per_minute = max(1, requests_per_minute)
        self._timestamps: list[float] = []

    async def acquire(self) -> None:
        now = time.monotonic()
        cutoff = now - 60.0
        self._timestamps = [ts for ts in self._timestamps if ts > cutoff]
        if len(self._timestamps) >= self._requests_per_minute:
            sleep_for = 60.0 - (now - self._timestamps[0]) + 0.05
            await asyncio.sleep(max(sleep_for, 0.0))
        self._timestamps.append(time.monotonic())


async def fetch_targets_from_subscriptions(client: Any, limit_dialogs: int = 300) -> list[ChannelTarget]:
    targets: list[ChannelTarget] = []
    async for dialog in client.get_dialogs(limit=limit_dialogs):
        chat = dialog.chat
        chat_type = str(getattr(chat, "type", "")).lower()
        if "channel" in chat_type or "supergroup" in chat_type:
            username = getattr(chat, "username", None)
            if not username:
                continue
            title = getattr(chat, "title", None) or username
            targets.append(ChannelTarget(username=username, title=title, is_supergroup="supergroup" in chat_type))
    return targets


async def fetch_target_by_username(client: Any, username: str) -> ChannelTarget:
    chat = await client.get_chat(username)
    chat_type = str(getattr(chat, "type", "")).lower()
    return ChannelTarget(
        username=username,
        title=getattr(chat, "title", None) or username,
        is_supergroup="supergroup" in chat_type,
    )


async def fetch_history(client: Any, username: str, limit: int) -> list[Any]:
    messages: list[Any] = []
    async for msg in client.get_chat_history(username, limit=limit):
        messages.append(msg)
    return messages


async def safe_fetch_history(client: Any, username: str, limit: int) -> list[Any]:
    try:
        return await fetch_history(client, username, limit=limit)
    except FloodWait as err:
        await asyncio.sleep(err.value)
        return await fetch_history(client, username, limit=limit)
    except (ChannelPrivate, UsernameNotOccupied):
        return []


async def fetch_history_resilient(
    client: Any,
    username: str,
    limit: int,
    *,
    probe_limit: int,
    max_retries_per_chat: int,
    base_delay_sec: float,
    rate_limiter: GlobalRateLimiter,
) -> HistoryFetchResult:
    retries = 0
    flood_wait_count = 0
    last_error = ""
    resolved_limit = max(1, int(limit))
    resolved_probe = max(1, min(int(probe_limit), resolved_limit))

    async def _fetch_with_retry(fetch_limit: int) -> list[Any]:
        nonlocal retries
        nonlocal flood_wait_count
        nonlocal last_error
        attempts = 0
        while True:
            await rate_limiter.acquire()
            try:
                return await fetch_history(client, username, limit=fetch_limit)
            except FloodWait as err:
                flood_wait_count += 1
                last_error = f"FloodWait:{getattr(err, 'value', 'unknown')}"
                if attempts >= max_retries_per_chat:
                    raise
                attempts += 1
                retries += 1
                wait_sec = float(getattr(err, "value", 1))
                jitter = random.uniform(0.0, max(base_delay_sec, 0.1))
                await asyncio.sleep(wait_sec + jitter)
            except (ChannelPrivate, UsernameNotOccupied):
                raise
            except Exception as err:  # noqa: BLE001
                last_error = str(err)
                if attempts >= max_retries_per_chat:
                    raise
                attempts += 1
                retries += 1
                backoff = (2 ** attempts) * max(base_delay_sec, 0.1)
                jitter = random.uniform(0.0, max(base_delay_sec, 0.1))
                await asyncio.sleep(backoff + jitter)

    try:
        probe_messages = await _fetch_with_retry(resolved_probe)
    except FloodWait:
        return HistoryFetchResult(
            messages=[],
            status="floodwait_exhausted",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=last_error or "FloodWait exhausted",
        )
    except ChannelPrivate:
        return HistoryFetchResult(
            messages=[],
            status="private_or_forbidden",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error="ChannelPrivate",
        )
    except UsernameNotOccupied:
        return HistoryFetchResult(
            messages=[],
            status="username_not_occupied",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error="UsernameNotOccupied",
        )
    except Exception as err:  # noqa: BLE001
        return HistoryFetchResult(
            messages=[],
            status="fatal_error",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=str(err),
        )

    if not probe_messages:
        return HistoryFetchResult(
            messages=[],
            status="empty",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=last_error,
        )

    if resolved_limit <= resolved_probe:
        return HistoryFetchResult(
            messages=probe_messages,
            status="ok",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=last_error,
        )

    try:
        full_messages = await _fetch_with_retry(resolved_limit)
        return HistoryFetchResult(
            messages=full_messages,
            status="ok",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=last_error,
        )
    except FloodWait:
        return HistoryFetchResult(
            messages=probe_messages,
            status="partial_probe_only",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=last_error or "FloodWait during full fetch",
        )
    except Exception as err:  # noqa: BLE001
        return HistoryFetchResult(
            messages=probe_messages,
            status="partial_probe_only",
            retries=retries,
            flood_wait_count=flood_wait_count,
            last_error=str(err),
        )


def build_post_url(username: str, message_id: int | None) -> str | None:
    if not username or not message_id:
        return None
    if str(username).startswith("http://") or str(username).startswith("https://"):
        return None
    return f"https://t.me/{username}/{message_id}"
