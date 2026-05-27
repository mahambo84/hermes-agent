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
class ChannelAnalysisResult:
    title: str
    username: str
    ranked_posts: list["RankedPost"]
    status: str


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
        return "\n".join(lines)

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


def _post_title(text: str, max_len: int = 110) -> str:
    normalized = " ".join((text or "").split())
    if not normalized:
        return "[медиа]"
    if len(normalized) <= max_len:
        return normalized
    return normalized[: max_len - 1].rstrip() + "…"


def render_compact_telegram_report(
    *,
    generated_at: datetime,
    max_age_hours: float,
    active_count: int,
    total_count: int,
    empty_count: int,
    channels: list[ChannelAnalysisResult],
) -> str:
    header_time = generated_at.strftime("%d.%m %H:%M")
    if max_age_hours > 0:
        age_label = (
            f"{int(max_age_hours)}ч"
            if float(max_age_hours).is_integer()
            else f"{max_age_hours:g}ч"
        )
    else:
        age_label = "все"

    lines = [
        f"📊 Telegram · {age_label} · {header_time} · {active_count}/{total_count}",
        "",
    ]

    sections_added = 0
    for channel in channels:
        if channel.status != "ok" or not channel.ranked_posts:
            continue
        if sections_added:
            lines.append("")
        lines.append(f"📌 {channel.title}")
        for post in channel.ranked_posts:
            title = _post_title(post.text)
            if post.post_url:
                # *Important*: Hermes sends to Telegram in MarkdownV2 mode, and “bare” URLs
                # may get escaped in a way that prevents Telegram from auto-detecting them.
                # Using an explicit Markdown link guarantees clickability.
                lines.append(f"• {title} — [ссылка]({post.post_url})")
            else:
                lines.append(f"• {title} — недоступна")
        sections_added += 1

    if sections_added == 0:
        lines.append("За указанное окно новых постов не найдено.")

    if empty_count > 0 and max_age_hours > 0:
        lines.append("")
        lines.append(f"Без постов за {age_label}: {empty_count} каналов")

    return "\n".join(lines)


def now_local() -> datetime:
    return datetime.now()
