#!/usr/bin/env python3
"""
Конфигурация и CLI для Telegram Smart Analyzer.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class ScoringWeights:
    freshness: float = 3.0
    media: float = 2.5
    activity: float = 2.0
    mentions: float = 1.5
    views: float = 1.0
    noise_penalty: float = 2.0
    links_penalty: float = 0.5
    forwarded_bonus: float = 0.5


@dataclass(frozen=True)
class AnalyzerConfig:
    channels: list[str]
    all_subscriptions: bool
    history_limit: int
    top_posts: int
    min_score: float
    safe_mode: bool
    include_views: bool
    with_entities: bool
    with_trend: bool
    max_age_hours: float
    max_retries_per_chat: int
    base_delay_sec: float
    global_rpm: int
    probe_limit: int
    max_chats_per_run: int
    compact: bool
    trend_store_path: Path
    session_file: Path
    scoring: ScoringWeights


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smart_analyzer_final.py",
        description="Умный анализатор Telegram-каналов с детерминированным скорингом.",
    )
    parser.add_argument(
        "--channels",
        default="",
        help="Список каналов через запятую (например: channel1,channel2).",
    )
    parser.add_argument(
        "--all-subscriptions",
        action="store_true",
        help="Анализировать все подписки (каналы и супергруппы) вместо фиксированного списка.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Сколько сообщений запрашивать из каждого канала.",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=5,
        help="Сколько топ-постов выводить по каждому каналу.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=4.0,
        help="Минимальный скор для метрики активных постов.",
    )
    parser.add_argument(
        "--safe-mode",
        action="store_true",
        help="Продолжать выполнение при ошибках отдельных каналов.",
    )
    parser.add_argument(
        "--include-views",
        action="store_true",
        help="Включать вклад просмотров в скоринг, если Telegram API вернул views.",
    )
    parser.add_argument(
        "--session-file",
        default=str(Path.home() / ".hermes" / "digest" / "runtime" / "tg_sessions" / "digest_user.session"),
        help="Абсолютный путь к файлу .session.",
    )
    parser.add_argument(
        "--with-entities",
        action="store_true",
        help="Добавить извлечение сущностей в отчет.",
    )
    parser.add_argument(
        "--with-trend",
        action="store_true",
        help="Добавить расчет тренда тем относительно прошлого запуска.",
    )
    parser.add_argument(
        "--max-age-hours",
        type=float,
        default=None,
        help="Фильтровать посты старше указанного количества часов (например: 12).",
    )
    parser.add_argument(
        "--max-retries-per-chat",
        type=int,
        default=3,
        help="Максимум повторов на чат при FloodWait/временных сбоях.",
    )
    parser.add_argument(
        "--base-delay-sec",
        type=float,
        default=1.5,
        help="Базовая задержка между повторами в секундах.",
    )
    parser.add_argument(
        "--global-rpm",
        type=int,
        default=20,
        help="Глобальный лимит запросов в минуту для всего прогона.",
    )
    parser.add_argument(
        "--probe-limit",
        type=int,
        default=2,
        help="Сколько сообщений запрашивать в пробной фазе доступности.",
    )
    parser.add_argument(
        "--max-chats-per-run",
        type=int,
        default=0,
        help="Мягкий предохранитель: 0 = без ограничения количества чатов за запуск.",
    )
    parser.add_argument(
        "--trend-store",
        default=str(Path.home() / ".hermes" / "skills" / "social-media" / "telegram-channels-monitor" / "runtime" / "topic_trends.json"),
        help="Путь к JSON-хранилищу трендов тем.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Компактный Telegram-отчёт в stdout; диагностика уходит в stderr.",
    )
    return parser


def parse_config(argv: Optional[list[str]] = None) -> AnalyzerConfig:
    parser = build_parser()
    args = parser.parse_args(argv)

    channels = [item.strip() for item in args.channels.split(",") if item.strip()]

    if args.limit < 1:
        parser.error("--limit должен быть больше 0.")
    if args.top < 1:
        parser.error("--top должен быть больше 0.")
    if args.min_score < 0:
        parser.error("--min-score не может быть отрицательным.")
    if args.max_retries_per_chat < 0:
        parser.error("--max-retries-per-chat не может быть отрицательным.")
    if args.base_delay_sec < 0:
        parser.error("--base-delay-sec не может быть отрицательным.")
    if args.global_rpm < 1:
        parser.error("--global-rpm должен быть больше 0.")
    if args.probe_limit < 1:
        parser.error("--probe-limit должен быть больше 0.")
    if args.max_chats_per_run < 0:
        parser.error("--max-chats-per-run не может быть отрицательным.")

    return AnalyzerConfig(
        channels=channels,
        all_subscriptions=args.all_subscriptions,
        history_limit=args.limit,
        top_posts=args.top,
        min_score=args.min_score,
        safe_mode=args.safe_mode,
        include_views=args.include_views,
        with_entities=args.with_entities,
        with_trend=args.with_trend,
        max_age_hours=args.max_age_hours or 0.0,
        max_retries_per_chat=args.max_retries_per_chat,
        base_delay_sec=args.base_delay_sec,
        global_rpm=args.global_rpm,
        probe_limit=args.probe_limit,
        max_chats_per_run=args.max_chats_per_run,
        compact=args.compact,
        trend_store_path=Path(args.trend_store),
        session_file=Path(args.session_file),
        scoring=ScoringWeights(),
    )
