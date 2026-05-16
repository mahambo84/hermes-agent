"""MTProto-клиент для Telegram источников.

* Использует Pyrogram c persistent session-файлом.
* Применяется во всех путях, где Bot API недоступен (чтение каналов).
* Не предназначен для отправки сообщений пользователю — только сбор контента.

! ВАЖНО: session-файл эквивалентен полному доступу к аккаунту. Хранится в
! TELEGRAM_SESSION_DIR с правами 600 и НИКОГДА не коммитится в git.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# * Pyrogram импортируется лениво, чтобы collect_sources не падал при его
# * отсутствии, когда MTProto-стадия отключена.
try:
    from pyrogram import Client  # type: ignore
    from pyrogram.errors import (  # type: ignore
        FloodWait,
        PeerIdInvalid,
        UsernameInvalid,
        UsernameNotOccupied,
    )
    PYROGRAM_AVAILABLE = True
except Exception:  # noqa: BLE001
    PYROGRAM_AVAILABLE = False
    Client = object  # type: ignore[assignment, misc]


logger = logging.getLogger("hermes.telegram_mtproto")

DEFAULT_SESSION_NAME = "digest_user"
DEFAULT_RATE_LIMIT_PER_MIN = 20
DEFAULT_CACHE_TTL_S = 180


@dataclass
class TelegramPost:
    """Унифицированный пост для пайплайна (совместим с web-постом)."""

    handle: str
    message_id: int
    posted_at_utc: str
    text: str
    url: str
    has_media: bool
    views: int | None = None
    forwards: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class _CacheEntry:
    posts: list[TelegramPost]
    fetched_at: float


class _RateLimiter:
    """Скользящее окно 60 секунд, не более N запросов."""

    def __init__(self, per_minute: int) -> None:
        self._per_minute = max(1, per_minute)
        self._timestamps: list[float] = []

    def acquire(self) -> None:
        now = time.monotonic()
        cutoff = now - 60.0
        self._timestamps = [t for t in self._timestamps if t > cutoff]
        if len(self._timestamps) >= self._per_minute:
            sleep_for = 60.0 - (now - self._timestamps[0]) + 0.05
            time.sleep(max(sleep_for, 0.0))
        self._timestamps.append(time.monotonic())


class TelegramMTProtoClient:
    """Sync-обёртка над Pyrogram для нашего пайплайна.

    ? Pyrogram сам по себе async; мы строим persistent loop в одном потоке,
    ? чтобы вызывать клиент из синхронного кода collect_sources.py без
    ? переписывания всего pipeline на asyncio.
    """

    def __init__(
        self,
        api_id: int | str | None = None,
        api_hash: str | None = None,
        session_dir: str | Path | None = None,
        session_name: str = DEFAULT_SESSION_NAME,
        rate_limit_per_min: int = DEFAULT_RATE_LIMIT_PER_MIN,
        cache_ttl_s: int = DEFAULT_CACHE_TTL_S,
    ) -> None:
        self._api_id = int(api_id or os.environ.get("TELEGRAM_API_ID", "0") or 0)
        self._api_hash = api_hash or os.environ.get("TELEGRAM_API_HASH", "")
        sess_dir = Path(
            session_dir
            or os.environ.get(
                "TELEGRAM_SESSION_DIR",
                "/home/maksim/.hermes/digest/runtime/tg_sessions",
            )
        )
        sess_dir.mkdir(parents=True, exist_ok=True)
        try:
            sess_dir.chmod(0o700)
        except OSError:
            pass
        self._session_dir = sess_dir
        self._session_name = session_name
        self._rate_limiter = _RateLimiter(rate_limit_per_min)
        self._cache: dict[str, _CacheEntry] = {}
        self._cache_ttl_s = cache_ttl_s
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: Any | None = None

    # * --- public API ---------------------------------------------------

    def is_available(self) -> bool:
        """Проверка преконсиций до создания соединения."""
        if not PYROGRAM_AVAILABLE:
            return False
        if self._api_id <= 0 or not self._api_hash:
            return False
        if not (self._session_dir / f"{self._session_name}.session").exists():
            return False
        return True

    def availability_reason(self) -> str:
        if not PYROGRAM_AVAILABLE:
            return "pyrogram_not_installed"
        if self._api_id <= 0:
            return "telegram_api_id_missing"
        if not self._api_hash:
            return "telegram_api_hash_missing"
        if not (self._session_dir / f"{self._session_name}.session").exists():
            return "session_file_missing"
        return "ok"

    def get_recent_posts(
        self,
        handle: str,
        limit: int = 20,
        since_utc_iso: str | None = None,
    ) -> list[TelegramPost]:
        """Список последних постов канала, отсортированы новые → старые."""
        if not self.is_available():
            return []
        cache_key = f"{handle}|{limit}|{since_utc_iso or ''}"
        cached = self._cache.get(cache_key)
        if cached and (time.monotonic() - cached.fetched_at) < self._cache_ttl_s:
            return cached.posts
        try:
            posts = self._run(self._fetch_posts(handle, limit, since_utc_iso))
        except Exception as exc:  # noqa: BLE001
            logger.warning("mtproto_fetch_failed handle=%s err=%s", handle, exc)
            return []
        self._cache[cache_key] = _CacheEntry(posts=posts, fetched_at=time.monotonic())
        return posts

    def resolve_handle(self, query: str) -> list[dict[str, Any]]:
        """Поиск канала по имени (используем при обнаружении кривых handles)."""
        if not self.is_available():
            return []
        try:
            return self._run(self._search_chats(query))
        except Exception as exc:  # noqa: BLE001
            logger.warning("mtproto_resolve_failed q=%s err=%s", query, exc)
            return []

    def get_chat_meta(self, handle: str) -> dict[str, Any] | None:
        """Базовые метаданные канала (id, type, members_count, description)."""
        if not self.is_available():
            return None
        try:
            return self._run(self._get_chat_meta(handle))
        except Exception as exc:  # noqa: BLE001
            logger.warning("mtproto_meta_failed handle=%s err=%s", handle, exc)
            return None

    def shutdown(self) -> None:
        if self._loop is None:
            return
        asyncio.set_event_loop(self._loop)
        try:
            if self._client is not None:
                stop_result = self._client.stop()
                if inspect.isawaitable(stop_result):
                    self._loop.run_until_complete(stop_result)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._loop.close()
        except Exception:  # noqa: BLE001
            pass
        self._loop = None
        self._client = None

    # * --- internals ----------------------------------------------------

    def _run(self, coro: Any) -> Any:
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        if self._client is None:
            self._client = Client(
                name=self._session_name,
                api_id=self._api_id,
                api_hash=self._api_hash,
                workdir=str(self._session_dir),
                in_memory=False,
                no_updates=True,
            )
            start_result = self._client.start()
            if inspect.isawaitable(start_result):
                self._loop.run_until_complete(start_result)
        try:
            return self._loop.run_until_complete(coro)
        except Exception:
            # * Если упали до запуска корутины, закрываем её явно чтобы не
            # * получить RuntimeWarning "coroutine was never awaited".
            close_fn = getattr(coro, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:  # noqa: BLE001
                    pass
            raise

    async def _fetch_posts(
        self,
        handle: str,
        limit: int,
        since_utc_iso: str | None,
    ) -> list[TelegramPost]:
        self._rate_limiter.acquire()
        normalized = handle.lstrip("@")
        results: list[TelegramPost] = []
        try:
            async for msg in self._client.get_chat_history(normalized, limit=limit):
                text = (msg.text or msg.caption or "") if msg else ""
                posted_at = (
                    msg.date.isoformat()
                    if getattr(msg, "date", None)
                    else ""
                )
                if since_utc_iso and posted_at and posted_at < since_utc_iso:
                    continue
                results.append(
                    TelegramPost(
                        handle=f"@{normalized}",
                        message_id=int(msg.id),
                        posted_at_utc=posted_at,
                        text=text,
                        url=f"https://t.me/{normalized}/{msg.id}",
                        has_media=bool(getattr(msg, "media", None)),
                        views=getattr(msg, "views", None),
                        forwards=getattr(msg, "forwards", None),
                        raw={},
                    )
                )
        except FloodWait as exc:  # noqa: PERF203
            wait_for = int(getattr(exc, "value", 30))
            logger.warning("flood_wait handle=%s wait=%ss", handle, wait_for)
            await asyncio.sleep(min(wait_for, 60))
            return []
        except (PeerIdInvalid, UsernameInvalid, UsernameNotOccupied):
            return []
        return results

    async def _search_chats(self, query: str) -> list[dict[str, Any]]:
        self._rate_limiter.acquire()
        out: list[dict[str, Any]] = []
        search_fn = getattr(self._client, "search_public_chats", None)
        if search_fn is None:
            # * Совместимость: в части версий/форков есть только search_global.
            search_fn = getattr(self._client, "search_global", None)
        if search_fn is None:
            return out
        try:
            async for chat in self._iterate_chat_search(search_fn, query):
                out.append(
                    {
                        "username": getattr(chat, "username", None),
                        "title": getattr(chat, "title", None),
                        "type": str(getattr(chat, "type", "")),
                        "members_count": getattr(chat, "members_count", None),
                    }
                )
        except FloodWait as exc:  # noqa: PERF203
            wait_for = int(getattr(exc, "value", 30))
            await asyncio.sleep(min(wait_for, 60))
        return out

    async def _iterate_chat_search(self, search_fn: Any, query: str) -> Any:
        """Нормализует разные сигнатуры/типы возврата методов поиска Pyrogram."""

        # ! В разных версиях Pyrogram метод может принимать (query) или
        # ! (query, limit=...). Сначала пробуем базовый вызов, затем fallback.
        try:
            raw_result = search_fn(query)
        except TypeError:
            raw_result = search_fn(query, limit=10)

        if inspect.isawaitable(raw_result):
            raw_result = await raw_result

        if hasattr(raw_result, "__aiter__"):
            async for item in raw_result:
                yield item
            return

        if raw_result is None:
            return

        for item in raw_result:
            yield item

    async def _get_chat_meta(self, handle: str) -> dict[str, Any] | None:
        self._rate_limiter.acquire()
        try:
            chat = await self._client.get_chat(handle.lstrip("@"))
        except (PeerIdInvalid, UsernameInvalid, UsernameNotOccupied):
            return None
        return {
            "id": getattr(chat, "id", None),
            "username": getattr(chat, "username", None),
            "title": getattr(chat, "title", None),
            "type": str(getattr(chat, "type", "")),
            "members_count": getattr(chat, "members_count", None),
            "description": getattr(chat, "description", None) or "",
        }


# * --- shared singleton ---------------------------------------------------

_default_client: TelegramMTProtoClient | None = None


def get_default_client() -> TelegramMTProtoClient:
    global _default_client
    if _default_client is None:
        _default_client = TelegramMTProtoClient()
    return _default_client


def reset_default_client() -> None:
    global _default_client
    if _default_client is not None:
        _default_client.shutdown()
    _default_client = None


__all__ = [
    "PYROGRAM_AVAILABLE",
    "TelegramPost",
    "TelegramMTProtoClient",
    "get_default_client",
    "reset_default_client",
]
