#!/usr/bin/env python3
"""
Форматирование отчета по каналу.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from scoring import PostScore


@dataclass(frozen=True)
class RankedPost:
    msg: Any
    score: PostScore
    has_media: bool
    views: int
    text: str
    age_hours: float
    post_url: str | None


def _preview_text(text: str, max_len: int = 90) -> str:
    normalized = " ".join((text or "").split())
    if not normalized:
        return "[Медиа/без текста]"
    return normalized[:max_len] + ("..." if len(normalized) > max_len else "")


def render_channel_section(
    title: str,
    ranked_posts: list[RankedPost],
    min_score: float,
    status: str = "ok",
    last_error: str = "",
    retries: int = 0,
) -> str:
    lines: list[str] = []
    lines.append(f"📌 {title}")

    if not ranked_posts:
        if status in {"empty", "empty_after_filter"}:
            lines.append("   ⚠️ Нет новых сообщений в заданном окне анализа")
        elif status in {"floodwait_exhausted", "partial_probe_only"}:
            lines.append("   ⚠️ Сообщения недоступны из-за ограничения API (FloodWait)")
        elif status in {"private_or_forbidden", "username_not_occupied"}:
            lines.append("   ⚠️ Чат недоступен или приватный")
        else:
            lines.append("   ⚠️ Нет доступных сообщений")
        if retries > 0:
            lines.append(f"   ↻ Повторов: {retries}")
        if last_error:
            lines.append(f"   ℹ️ Причина: {last_error}")
        return "\\n".join(lines)

    lines.append("")
    lines.append("   🔥 Топ:")
    lines.append("   --------")

    for idx, item in enumerate(ranked_posts, start=1):
        date_str = item.msg.date.strftime("%d.%m %H:%M") if getattr(item.msg, "date", None) else "неизвестно"
        icon = "🔥" if item.score.total >= 6 else "⭐"
        lines.append(f"{icon} {idx}. [{date_str}] {item.score.total:.0f}")
        lines.append(f"   {_preview_text(item.text)}")
        lines.append(f"   🔗 Смотреть: {item.post_url if item.post_url else 'недоступна'}")

    return "\n".join(lines)


def now_local() -> datetime:
    return datetime.now()
