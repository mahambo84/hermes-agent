#!/usr/bin/env python3
"""
Telegram Smart Analyzer Final (v3).
"""

from __future__ import annotations

import asyncio
import sys

from client import TelegramClientManager
from collector import (
    ChannelTarget,
    GlobalRateLimiter,
    build_post_url,
    fetch_history_resilient,
    fetch_target_by_username,
    fetch_targets_from_subscriptions,
)
from config import AnalyzerConfig, parse_config
from report import (
    ChannelAnalysisResult,
    RankedPost,
    now_local,
    render_channel_section,
    render_compact_telegram_report,
)
from scoring import score_message
from topic_features import detect_topic_cluster
from trend_store import TrendStore


DEFAULT_CHANNELS: list[tuple[str, str]] = [
    ("skodakodiaq_chat", "Шкода Кодиак"),
    ("Moscow_Central_Diameters_3", "МЦД-3 Раменское-Зеленоград"),
    ("cyber_MipZ", "КиберВойна и мiрZ"),
]


def _log(message: str, *, compact: bool) -> None:
    print(message, file=sys.stderr if compact else sys.stdout)


async def resolve_targets(client, cfg: AnalyzerConfig) -> list[ChannelTarget]:
    if cfg.all_subscriptions:
        targets = await fetch_targets_from_subscriptions(client)
        if cfg.max_chats_per_run > 0:
            return targets[: cfg.max_chats_per_run]
        return targets

    if cfg.channels:
        targets: list[ChannelTarget] = []
        for username in cfg.channels:
            targets.append(await fetch_target_by_username(client, username))
        if cfg.max_chats_per_run > 0:
            return targets[: cfg.max_chats_per_run]
        return targets

    # * Поведение по умолчанию оставляет обратную совместимость для cron.
    targets = [ChannelTarget(username=item[0], title=item[1], is_supergroup=True) for item in DEFAULT_CHANNELS]
    if cfg.max_chats_per_run > 0:
        return targets[: cfg.max_chats_per_run]
    return targets


async def analyze_target(
    client,
    target: ChannelTarget,
    cfg: AnalyzerConfig,
    trend_store: TrendStore,
    rate_limiter: GlobalRateLimiter,
) -> tuple[str, dict[str, int], dict[str, str | int], ChannelAnalysisResult]:
    await client.get_chat(target.username)
    now = now_local()
    fetch_result = await fetch_history_resilient(
        client,
        target.username,
        cfg.history_limit,
        probe_limit=cfg.probe_limit,
        max_retries_per_chat=cfg.max_retries_per_chat,
        base_delay_sec=cfg.base_delay_sec,
        rate_limiter=rate_limiter,
    )
    messages = fetch_result.messages
    topic_counts: dict[str, int] = {}

    ranked: list[RankedPost] = []
    for msg in messages:
        # Фильтр по возрасту поста (если указан)
        if cfg.max_age_hours > 0:
            msg_date = getattr(msg, "date", None)
            age_hours = (now - msg_date).total_seconds() / 3600 if msg_date else float("inf")
            if age_hours > cfg.max_age_hours:
                continue

        raw_text = getattr(msg, "text", None) or getattr(msg, "caption", None) or ""
        topic = detect_topic_cluster(str(raw_text))
        topic_counts[topic] = topic_counts.get(topic, 0) + 1
        delta = trend_store.trend_delta(topic, topic_counts[topic]) if cfg.with_trend else None

        post_score = score_message(
            msg=msg,
            now=now,
            weights=cfg.scoring,
            include_views=cfg.include_views,
            is_supergroup=target.is_supergroup,
            with_entities=cfg.with_entities,
            trend_delta=delta,
        )
        msg_date = getattr(msg, "date", None)
        age_hours = (now - msg_date).total_seconds() / 3600 if msg_date else 0
        text = raw_text
        ranked.append(
            RankedPost(
                msg=msg,
                score=post_score,
                has_media=bool(getattr(msg, "media", None)),
                views=int(getattr(msg, "views", 0) or 0),
                text=str(text),
                age_hours=age_hours,
                post_url=build_post_url(target.username, getattr(msg, "id", None)),
            )
        )

    ranked.sort(key=lambda item: item.score.total, reverse=True)
    top_ranked = ranked[: cfg.top_posts]
    effective_status = fetch_result.status
    effective_error = fetch_result.last_error
    # * История может быть получена успешно, но после фильтра по age/top
    # * итоговый список пуст. Это отдельный тип деградации для метрик.
    if fetch_result.status == "ok" and not top_ranked:
        effective_status = "empty_after_filter"
        if not effective_error:
            effective_error = "no_posts_after_filters"

    section = render_channel_section(
        title=target.title,
        ranked_posts=top_ranked,
        min_score=cfg.min_score,
        status=effective_status,
        last_error=effective_error,
        retries=fetch_result.retries,
    )
    diag = {
        "status": effective_status,
        "retries": fetch_result.retries,
        "flood_wait_count": fetch_result.flood_wait_count,
        "last_error": effective_error,
    }
    channel_result = ChannelAnalysisResult(
        title=target.title,
        username=target.username,
        ranked_posts=top_ranked,
        status=effective_status,
    )
    return section, topic_counts, diag, channel_result


async def run(cfg: AnalyzerConfig) -> int:
    compact = cfg.compact

    if not compact:
        print("=" * 80)
        print("🔍 УМНЫЙ АНАЛИЗАТОР TELEGRAM КАНАЛОВ (Final v3)")
        print("Оценка: свежесть + медиа + активность + упоминания (+ просмотры опционально)")
        print("=" * 80)

    try:
        async with TelegramClientManager(cfg.session_file) as client:
            trend_store = TrendStore.load(cfg.trend_store_path)
            me = await client.get_me()
            _log(
                f"✅ Вход как: @{getattr(me, 'username', 'unknown')} ({getattr(me, 'first_name', '')})",
                compact=compact,
            )

            targets = await resolve_targets(client, cfg)
            if not targets:
                if compact:
                    print("📊 Telegram · нет каналов для анализа")
                else:
                    print("⚠️ Не найдено каналов для анализа.")
                return 2

            _log(f"📊 Каналов для анализа: {len(targets)}", compact=compact)

            failed = 0
            aggregated_topics: dict[str, int] = {}
            channel_results: list[ChannelAnalysisResult] = []
            metrics = {
                "processed_total": 0,
                "success_count": 0,
                "floodwait_count": 0,
                "private_count": 0,
                "empty_count": 0,
                "empty_fetch_count": 0,
                "empty_after_filter_count": 0,
                "fatal_count": 0,
            }
            chat_diagnostics: list[dict[str, str | int]] = []
            deferred_targets: list[ChannelTarget] = []
            rate_limiter = GlobalRateLimiter(cfg.global_rpm)
            for target in targets:
                if not compact:
                    print(f"\n{'=' * 60}")
                try:
                    section, topic_counts, diag, channel_result = await analyze_target(
                        client,
                        target,
                        cfg,
                        trend_store,
                        rate_limiter,
                    )
                    channel_results.append(channel_result)
                    if not compact:
                        print(section)
                    metrics["processed_total"] += 1
                    status = str(diag.get("status", "unknown"))
                    if status == "ok":
                        metrics["success_count"] += 1
                    elif status in {"floodwait_exhausted", "partial_probe_only"}:
                        metrics["floodwait_count"] += 1
                        deferred_targets.append(target)
                    elif status in {"private_or_forbidden", "username_not_occupied"}:
                        metrics["private_count"] += 1
                    elif status == "empty":
                        metrics["empty_count"] += 1
                        metrics["empty_fetch_count"] += 1
                    elif status == "empty_after_filter":
                        metrics["empty_after_filter_count"] += 1
                    else:
                        metrics["fatal_count"] += 1
                    chat_diagnostics.append(
                        {
                            "username": target.username,
                            "status": status,
                            "retries": int(diag.get("retries", 0)),
                            "flood_wait_count": int(diag.get("flood_wait_count", 0)),
                            "last_error": str(diag.get("last_error", "")),
                        }
                    )
                    for topic, count in topic_counts.items():
                        aggregated_topics[topic] = aggregated_topics.get(topic, 0) + count
                except Exception as err:
                    failed += 1
                    metrics["processed_total"] += 1
                    metrics["fatal_count"] += 1
                    channel_results.append(
                        ChannelAnalysisResult(
                            title=target.title,
                            username=target.username,
                            ranked_posts=[],
                            status="fatal_error",
                        )
                    )
                    _log(f"❌ Ошибка обработки @{target.username}: {err}", compact=compact)
                    chat_diagnostics.append(
                        {
                            "username": target.username,
                            "status": "fatal_error",
                            "retries": 0,
                            "flood_wait_count": 0,
                            "last_error": str(err),
                        }
                    )
                    if not cfg.safe_mode:
                        return 1

            if deferred_targets:
                _log("\n🔁 Повторная попытка для чатов с ограничениями API...", compact=compact)
            for target in deferred_targets:
                if not compact:
                    print(f"\n{'=' * 60}")
                    print(f"Повтор @{target.username}")
                try:
                    section, topic_counts, diag, channel_result = await analyze_target(
                        client,
                        target,
                        cfg,
                        trend_store,
                        rate_limiter,
                    )
                    channel_results.append(channel_result)
                    if not compact:
                        print(section)
                    chat_diagnostics.append(
                        {
                            "username": f"{target.username}#retry",
                            "status": str(diag.get("status", "unknown")),
                            "retries": int(diag.get("retries", 0)),
                            "flood_wait_count": int(diag.get("flood_wait_count", 0)),
                            "last_error": str(diag.get("last_error", "")),
                        }
                    )
                    for topic, count in topic_counts.items():
                        aggregated_topics[topic] = aggregated_topics.get(topic, 0) + count
                except Exception as err:
                    chat_diagnostics.append(
                        {
                            "username": f"{target.username}#retry",
                            "status": "fatal_error",
                            "retries": 0,
                            "flood_wait_count": 0,
                            "last_error": str(err),
                        }
                    )

            if cfg.with_trend:
                trend_store.save_counts(aggregated_topics)

            metrics["empty_count"] = (
                metrics["empty_fetch_count"] + metrics["empty_after_filter_count"]
            )

            if compact:
                print(
                    render_compact_telegram_report(
                        generated_at=now_local(),
                        max_age_hours=cfg.max_age_hours,
                        active_count=metrics["success_count"],
                        total_count=metrics["processed_total"],
                        empty_count=metrics["empty_after_filter_count"],
                        channels=channel_results,
                    )
                )
            else:
                print("\n📈 Диагностика выполнения:")
                print(f"- processed_total: {metrics['processed_total']}")
                print(f"- success_count: {metrics['success_count']}")
                print(f"- floodwait_count: {metrics['floodwait_count']}")
                print(f"- private_count: {metrics['private_count']}")
                print(f"- empty_count: {metrics['empty_count']}")
                print(f"- empty_fetch_count: {metrics['empty_fetch_count']}")
                print(f"- empty_after_filter_count: {metrics['empty_after_filter_count']}")
                print(f"- fatal_count: {metrics['fatal_count']}")
                if chat_diagnostics:
                    print("\n🧾 Причины по чатам:")
                    for item in chat_diagnostics:
                        print(
                            f"- @{item['username']}: status={item['status']}, retries={item['retries']}, "
                            f"flood_wait_count={item['flood_wait_count']}, last_error={item['last_error']}"
                        )

                print("\n" + "=" * 80)
                if failed == 0:
                    print("✅ Анализ завершен успешно!")
                else:
                    print(f"⚠️ Анализ завершен с ошибками каналов: {failed}")

            if failed == 0:
                return 0
            return 0 if cfg.safe_mode else 1
    except Exception as err:
        if compact:
            print(f"❌ Ошибка анализа: {err}")
        else:
            print(f"❌ Критическая ошибка запуска: {err}")
        return 1


def main(argv: list[str] | None = None) -> int:
    cfg = parse_config(argv)
    return asyncio.run(run(cfg))


if __name__ == "__main__":
    sys.exit(main())
