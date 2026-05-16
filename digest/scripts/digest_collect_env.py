#!/usr/bin/env python3
"""Единые env-дефолты сбора дайджеста для каталога 200+ источников (sources.yaml)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_SOURCES_FILE = HERMES_HOME / "digest" / "sources.yaml"

Profile = Literal["daily_full", "daily_ondemand", "weekly_full"]

# * Бюджеты стадий (сек) по профилю — согласованы с resolve_collect_timeout_sec в run_digest_pipeline.py.
_PROFILE_BUDGETS: dict[Profile, dict[str, str]] = {
    "daily_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "300",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "900",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "30",
        "DIGEST_COLLECT_TIMEOUT_SEC": "3600",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
    "daily_ondemand": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "600",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "30",
        "DIGEST_COLLECT_TIMEOUT_SEC": "2400",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "6",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
    "weekly_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "360",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1200",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "45",
        "DIGEST_COLLECT_TIMEOUT_SEC": "4200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "2",
    },
}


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
    sources = resolve_sources_file()
    os.environ["HERMES_DIGEST_SOURCES_FILE"] = str(sources)
    os.environ.setdefault("HERMES_HOME", str(HERMES_HOME))
    if mode:
        os.environ["HERMES_DIGEST_MODE"] = mode
    for key, value in _PROFILE_BUDGETS.get(profile, _PROFILE_BUDGETS["daily_full"]).items():
        os.environ.setdefault(key, value)
    os.environ.setdefault("HERMES_DIGEST_ENABLE_EMBEDDING", "1")
    os.environ.setdefault("DIGEST_PIPELINE_BACKEND", "hermes_delegate")
    os.environ.setdefault("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1")
    return sources


def apply_llm_selection_defaults() -> None:
    """Общие дефолты LLM-selection (cron 05:30 / 18:30)."""
    os.environ.setdefault("HERMES_LLM_SELECTION_ENABLED", "1")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_STAGE_SEC", "1200")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_SIZE", "8")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC", "150")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_RETRIES", "3")
    os.environ.setdefault("HERMES_HYBRID_INCLUDE_THRESHOLD", "2.5")
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    os.environ.setdefault("HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS", "2")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_TTL_DAYS", "7")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_MAX_NEW_PER_DAY", "80")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_REMOVE_AFTER_MISSES", "2")
