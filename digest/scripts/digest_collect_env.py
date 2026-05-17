#!/usr/bin/env python3
"""Единые env-дефолты сбора дайджеста для каталога 200+ источников (sources.yaml)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_SOURCES_FILE = HERMES_HOME / "digest" / "sources.yaml"

Profile = Literal["daily_full", "daily_ondemand", "weekly_full", "topic_brief_full"]

# * Бюджеты стадий (сек) по профилю — согласованы с resolve_collect_timeout_sec в run_digest_pipeline.py.
_PROFILE_BUDGETS: dict[Profile, dict[str, str]] = {
    "daily_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "420",
        "HERMES_WEBSITES_PER_URL_TIMEOUT_SEC": "12",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "300",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "900",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "30",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "DIGEST_MULTI_AGENT_TIMEOUT_SEC": "3600",
        "DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC": "1500",
        "DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC": "1800",
        "DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC": "1200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
    "daily_ondemand": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "240",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "600",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "30",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "DIGEST_COLLECT_TIMEOUT_SEC": "3600",
        "DIGEST_MULTI_AGENT_TIMEOUT_SEC": "3000",
        "DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC": "1200",
        "DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC": "1800",
        "DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC": "1200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "6",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
    "weekly_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "360",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "360",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1200",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "45",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "DIGEST_MULTI_AGENT_TIMEOUT_SEC": "4200",
        "DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC": "1500",
        "DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC": "1800",
        "DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC": "1200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
    "topic_brief_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "432",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "432",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1500",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "45",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
}


def _load_hermes_dotenv() -> bool:
    """Подгружает секреты из ``$HERMES_HOME/.env`` (TELEGRAM_API_*, ключи LLM и т.д.).

    Вызывается в начале ``apply_collect_env`` — Hermes-cron запускает pre-run script
    до ``load_dotenv`` в ``cron/scheduler.py``, поэтому без этого шага MTProto
    в ``digest_collect_sources_0630.py`` не видит ``TELEGRAM_API_ID`` / ``TELEGRAM_API_HASH``.

    ``override=False``: уже заданные в окружении переменные не перезаписываются.
    """
    env_path = HERMES_HOME / ".env"
    if not env_path.is_file():
        return False
    try:
        from dotenv import load_dotenv

        try:
            load_dotenv(str(env_path), override=False, encoding="utf-8")
        except UnicodeDecodeError:
            load_dotenv(str(env_path), override=False, encoding="latin-1")
        return True
    except ImportError:
        loaded = False
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            row = line.strip()
            if not row or row.startswith("#") or "=" not in row:
                continue
            key, _, value = row.partition("=")
            key = key.strip()
            if not key or key in os.environ:
                continue
            os.environ[key] = value.strip().strip("'\"")
            loaded = True
        return loaded


def _load_digest_pipeline_config() -> dict:
    """Фрагмент digest_pipeline из config.yaml (пустой dict при ошибке)."""
    try:
        import yaml

        cfg_path = HERMES_HOME / "config.yaml"
        if cfg_path.is_file():
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            block = cfg.get("digest_pipeline")
            return block if isinstance(block, dict) else {}
    except Exception:  # noqa: BLE001
        pass
    return {}


def _apply_ingest_queue_from_config() -> None:
    """HERMES_DIGEST_INGEST_* из config.yaml; env override сохраняется (setdefault)."""
    dp = _load_digest_pipeline_config()
    if not dp.get("ingest_queue_enabled", True):
        os.environ.setdefault("HERMES_DIGEST_INGEST_QUEUE", "0")
        return
    os.environ.setdefault("HERMES_DIGEST_INGEST_QUEUE", "1")
    mode = str(dp.get("ingest_queue_mode", "worker") or "worker").strip().lower()
    os.environ.setdefault("HERMES_DIGEST_INGEST_QUEUE_MODE", mode)
    batch = int(dp.get("ingest_queue_batch_size", 64) or 64)
    max_batches = int(dp.get("ingest_queue_max_batches", 200) or 200)
    os.environ.setdefault("HERMES_DIGEST_INGEST_BATCH", str(max(1, batch)))
    os.environ.setdefault("HERMES_DIGEST_INGEST_MAX_BATCHES", str(max(1, max_batches)))


def resolve_sources_file() -> Path:
    """Путь к боевому каталогу: env → config.yaml → default."""
    env_path = os.environ.get("HERMES_DIGEST_SOURCES_FILE", "").strip()
    if env_path:
        return Path(env_path)
    try:
        import yaml

        cfg_path = HERMES_HOME / "config.yaml"
        if cfg_path.is_file():
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            sp = (cfg.get("digest_pipeline") or {}).get("sources_path")
            if sp:
                return Path(str(sp))
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_SOURCES_FILE


def apply_collect_env(profile: Profile = "daily_full", *, mode: str | None = None) -> Path:
    """Выставляет env для полного каталога; возвращает путь к sources.yaml."""
    _load_hermes_dotenv()
    sources = resolve_sources_file()
    os.environ["HERMES_DIGEST_SOURCES_FILE"] = str(sources)
    os.environ.setdefault("HERMES_HOME", str(HERMES_HOME))
    if mode:
        os.environ["HERMES_DIGEST_MODE"] = mode
    for key, value in _PROFILE_BUDGETS.get(profile, _PROFILE_BUDGETS["daily_full"]).items():
        os.environ.setdefault(key, value)
    os.environ.setdefault("HERMES_DIGEST_ENABLE_EMBEDDING", "1")
    os.environ.setdefault("HERMES_EMBEDDING_MODEL", "text-embedding-mxbai-embed-large-v1")
    os.environ.setdefault("HERMES_EMBEDDING_BASE_URL", "http://127.0.0.1:8092/v1")
    os.environ.setdefault("HERMES_EMBEDDING_TIMEOUT_SEC", "20")
    os.environ.setdefault("HERMES_EMBEDDING_RETRIES", "2")
    os.environ.setdefault("HERMES_EMBEDDING_BATCH_SIZE", "64")
    os.environ.setdefault("HERMES_VPN_MANUAL_ONLY", "1")
    os.environ.setdefault("HERMES_VPN_PROFILE", "germaniya_156_118")
    os.environ.setdefault("HERMES_VPN_PROBE_URLS", "https://t.me,https://www.newsnow.co.uk")
    os.environ.setdefault("DIGEST_PIPELINE_BACKEND", "hermes_delegate")
    os.environ.setdefault("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1")
    _apply_ingest_queue_from_config()
    return sources


def apply_llm_selection_defaults() -> None:
    """Общие дефолты LLM-selection (cron 05:30 / 18:30)."""
    os.environ.setdefault("HERMES_LLM_SELECTION_ENABLED", "1")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_STAGE_SEC", "1200")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_SIZE", "8")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC", "180")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_RETRIES", "3")
    os.environ.setdefault("HERMES_HYBRID_INCLUDE_THRESHOLD", "2.5")
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    os.environ.setdefault("HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS", "2")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_TTL_DAYS", "7")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_MAX_NEW_PER_DAY", "80")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_REMOVE_AFTER_MISSES", "2")
