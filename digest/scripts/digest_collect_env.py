#!/usr/bin/env python3
"""Единые env-дефолты сбора дайджеста (operational catalog без websites)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
# * Полный мастер-каталог (256, incl. websites) — только для миграций и build_sources_operational_full.
MASTER_SOURCES_FILE = HERMES_HOME / "digest" / "sources.yaml"
# * Боевой каталог по умолчанию: RSS + TG + X + aggregators (~117).
DEFAULT_SOURCES_FILE = HERMES_HOME / "digest" / "sources_operational_full.yaml"

Profile = Literal["daily_full", "daily_ondemand", "weekly_full", "topic_brief_full"]

# * Бюджеты стадий (сек) по профилю — согласованы с resolve_collect_timeout_sec в run_digest_pipeline.py.
_PROFILE_BUDGETS: dict[Profile, dict[str, str]] = {
    "daily_full": {
        "HERMES_DIGEST_WINDOW_HOURS": "12",
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "0",
        "HERMES_WEBSITES_PER_URL_TIMEOUT_SEC": "12",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "300",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1800",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "120",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "1200",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "30",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "HERMES_STRICT_FULLTEXT_WORKERS": "6",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "DIGEST_MULTI_AGENT_TIMEOUT_SEC": "4500",
        "HERMES_INGRESS_MAX_MERGED_ITEMS": "350",
        "HERMES_EVIDENCE_TOP_K": "150",
        "DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC": "1500",
        "DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC": "1800",
        "DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC": "1200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "6",
    },
    "daily_ondemand": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "90",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "0",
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
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "6",
    },
    "weekly_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "0",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "360",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1800",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "150",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "1200",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "45",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "HERMES_STRICT_FULLTEXT_WORKERS": "6",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "DIGEST_MULTI_AGENT_TIMEOUT_SEC": "5040",
        "HERMES_INGRESS_MAX_MERGED_ITEMS": "450",
        "HERMES_EVIDENCE_TOP_K": "200",
        "DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC": "1500",
        "DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC": "1800",
        "DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC": "1200",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "6",
    },
    "topic_brief_full": {
        "HERMES_DIGEST_STAGE_BUDGET_RSS_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC": "0",
        "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC": "432",
        "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC": "1500",
        "HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC": "180",
        "HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC": "45",
        "HERMES_DIGEST_TG_POSTS_PER_CHANNEL": "12",
        "DIGEST_COLLECT_TIMEOUT_SEC": "5400",
        "HERMES_RSS_MAX_WORKERS": "6",
        "HERMES_WEBSITES_MAX_WORKERS": "8",
        "HERMES_SOCIAL_BROWSER_MAX_WORKERS": "6",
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


def _apply_ingress_and_relevance_from_config(profile: Profile) -> None:
    """HERMES_INGRESS_* / hybrid thresholds из config.yaml digest_pipeline."""
    dp = _load_digest_pipeline_config()
    ingress = dp.get("ingress") if isinstance(dp.get("ingress"), dict) else {}
    relevance = dp.get("relevance") if isinstance(dp.get("relevance"), dict) else {}
    profiles = ingress.get("profiles") if isinstance(ingress.get("profiles"), dict) else {}
    prof_block = profiles.get(profile) if isinstance(profiles.get(profile), dict) else {}
    if prof_block.get("max_merged_items_total") is not None:
        os.environ.setdefault(
            "HERMES_INGRESS_MAX_MERGED_ITEMS",
            str(int(prof_block["max_merged_items_total"])),
        )
    if prof_block.get("evidence_top_k") is not None:
        os.environ.setdefault("HERMES_EVIDENCE_TOP_K", str(int(prof_block["evidence_top_k"])))
    by_class = ingress.get("items_per_feed_by_class") if isinstance(ingress.get("items_per_feed_by_class"), dict) else {}
    for cls in ("C1", "C2", "C3", "C4", "C5"):
        if by_class.get(cls) is not None:
            os.environ.setdefault(f"HERMES_INGRESS_ITEMS_PER_FEED_{cls}", str(int(by_class[cls])))
    pr = ingress.get("priority_retry") if isinstance(ingress.get("priority_retry"), dict) else {}
    if pr.get("enabled") is not None:
        os.environ.setdefault(
            "HERMES_PRIORITY_RETRY_ENABLED",
            "1" if pr.get("enabled") else "0",
        )
    if pr.get("budget_sec") is not None:
        os.environ.setdefault("HERMES_PRIORITY_RETRY_BUDGET_SEC", str(int(pr["budget_sec"])))
    if pr.get("max_sources") is not None:
        os.environ.setdefault("HERMES_PRIORITY_RETRY_MAX_SOURCES", str(int(pr["max_sources"])))
    gap = ingress.get("catalog_gap") if isinstance(ingress.get("catalog_gap"), dict) else {}
    if gap.get("collect_content") is not None:
        os.environ.setdefault(
            "HERMES_CATALOG_GAP_COLLECT_CONTENT",
            "1" if gap.get("collect_content") else "0",
        )
    if gap.get("budget_sec") is not None:
        os.environ.setdefault("HERMES_CATALOG_GAP_BUDGET_SEC", str(int(gap["budget_sec"])))
    ft = ingress.get("fulltext") if isinstance(ingress.get("fulltext"), dict) else {}
    if ft.get("include_telegram") is not None:
        os.environ.setdefault(
            "HERMES_FULLTEXT_INCLUDE_TELEGRAM",
            "1" if ft.get("include_telegram") else "0",
        )
    if ft.get("embedding_fallback_warn_ratio") is not None:
        os.environ.setdefault(
            "HERMES_EMBEDDING_FALLBACK_WARN_RATIO",
            str(float(ft["embedding_fallback_warn_ratio"])),
        )
    if ft.get("budget_sec") is not None:
        os.environ.setdefault(
            "HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC",
            str(int(ft["budget_sec"])),
        )
    if ft.get("social_browser_budget_sec") is not None:
        os.environ.setdefault(
            "HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC",
            str(int(ft["social_browser_budget_sec"])),
        )
    if ft.get("strict_fulltext_workers") is not None:
        os.environ.setdefault(
            "HERMES_STRICT_FULLTEXT_WORKERS",
            str(int(ft["strict_fulltext_workers"])),
        )
    emb = dp.get("embedding") if isinstance(dp.get("embedding"), dict) else {}
    if emb.get("batch_size") is not None:
        os.environ.setdefault("HERMES_EMBEDDING_BATCH_SIZE", str(int(emb["batch_size"])))
    if emb.get("timeout_seconds") is not None:
        os.environ.setdefault("HERMES_EMBEDDING_TIMEOUT_SEC", str(int(emb["timeout_seconds"])))
    if emb.get("retries") is not None:
        os.environ.setdefault("HERMES_EMBEDDING_RETRIES", str(int(emb["retries"])))
    thr = emb.get("thresholds") if isinstance(emb.get("thresholds"), dict) else {}
    if thr.get("duplicate") is not None:
        os.environ.setdefault("HERMES_VECTOR_THRESHOLD_DUP", str(float(thr["duplicate"])))
    if thr.get("update") is not None:
        os.environ.setdefault("HERMES_VECTOR_THRESHOLD_UPDATE", str(float(thr["update"])))
    if thr.get("duplicate_weekly") is not None:
        os.environ.setdefault("HERMES_VECTOR_THRESHOLD_DUP_WEEKLY", str(float(thr["duplicate_weekly"])))
    storage = emb.get("storage") if isinstance(emb.get("storage"), dict) else {}
    if storage.get("duckdb_path"):
        os.environ.setdefault("HERMES_VECTOR_DUCKDB_PATH", str(storage["duckdb_path"]))
    if storage.get("parquet_dir"):
        os.environ.setdefault("HERMES_VECTOR_PARQUET_DIR", str(storage["parquet_dir"]))
    hist = emb.get("historical_knn") if isinstance(emb.get("historical_knn"), dict) else {}
    if hist.get("enabled") is not None:
        os.environ.setdefault(
            "HERMES_VECTOR_HISTORICAL_KNN",
            "1" if hist.get("enabled") else "0",
        )
    if relevance.get("lemmatize_ru") is not None:
        os.environ.setdefault(
            "HERMES_HYBRID_LEMMATIZE_RU",
            "1" if relevance.get("lemmatize_ru") else "0",
        )
    if relevance.get("hybrid_include_threshold") is not None:
        os.environ.setdefault(
            "HERMES_HYBRID_INCLUDE_THRESHOLD",
            str(float(relevance["hybrid_include_threshold"])),
        )
    if relevance.get("hybrid_review_threshold") is not None:
        os.environ.setdefault(
            "HERMES_HYBRID_REVIEW_THRESHOLD",
            str(float(relevance["hybrid_review_threshold"])),
        )
    if relevance.get("hybrid_hard_include_min_signals") is not None:
        os.environ.setdefault(
            "HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS",
            str(int(relevance["hybrid_hard_include_min_signals"])),
        )
    if relevance.get("llm_degraded_min_hybrid_for_include") is not None:
        os.environ.setdefault(
            "HERMES_LLM_DEGRADED_MIN_HYBRID",
            str(float(relevance["llm_degraded_min_hybrid_for_include"])),
        )
    ptrans = relevance.get("prefilter_translate") if isinstance(relevance.get("prefilter_translate"), dict) else {}
    if ptrans.get("enabled") is not None:
        # * Config must override stale cron/parent env (setdefault left prefilter off).
        os.environ["HERMES_PREFILTER_TRANSLATE"] = "1" if ptrans.get("enabled") else "0"
    if ptrans.get("max_items") is not None:
        os.environ.setdefault("HERMES_PREFILTER_TRANSLATE_MAX_ITEMS", str(int(ptrans["max_items"])))
    if ptrans.get("body_chars") is not None:
        os.environ.setdefault("HERMES_PREFILTER_TRANSLATE_BODY_CHARS", str(int(ptrans["body_chars"])))
    if ptrans.get("batch_size") is not None:
        os.environ.setdefault("HERMES_PREFILTER_TRANSLATE_BATCH_SIZE", str(int(ptrans["batch_size"])))
    llm_sel = dp.get("llm_selection") if isinstance(dp.get("llm_selection"), dict) else {}
    if llm_sel.get("parallel_workers") is not None:
        os.environ.setdefault(
            "HERMES_LLM_SELECTION_PARALLEL_WORKERS",
            str(int(llm_sel["parallel_workers"])),
        )
    if llm_sel.get("batch_size") is not None:
        os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_SIZE", str(int(llm_sel["batch_size"])))
    if llm_sel.get("batch_timeout_sec") is not None:
        os.environ.setdefault(
            "HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC",
            str(int(llm_sel["batch_timeout_sec"])),
        )
    if llm_sel.get("max_stage_sec") is not None:
        os.environ.setdefault("HERMES_LLM_SELECTION_MAX_STAGE_SEC", str(int(llm_sel["max_stage_sec"])))
    orch = dp.get("orchestrator") if isinstance(dp.get("orchestrator"), dict) else {}
    if orch.get("parallel_workers") is not None:
        os.environ["DIGEST_ORCHESTRATOR_PARALLEL_WORKERS"] = str(int(orch["parallel_workers"]))
    if llm_sel.get("needs_review_min_score") is not None:
        os.environ.setdefault(
            "HERMES_LLM_NEEDS_REVIEW_MIN_SCORE",
            str(float(llm_sel["needs_review_min_score"])),
        )
    _apply_lmstudio_from_config()


def _load_hermes_root_config() -> dict:
    try:
        import yaml

        cfg_path = HERMES_HOME / "config.yaml"
        if cfg_path.is_file():
            loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
    except Exception:  # noqa: BLE001
        pass
    return {}


def _apply_lmstudio_from_config() -> None:
    """TTL и сериализация LM Studio для digest-скриптов (env для lmstudio_chat.py)."""
    ls = _load_hermes_root_config().get("lmstudio")
    if not isinstance(ls, dict):
        ls = {}
    try:
        ttl = int(ls.get("idle_ttl_seconds", 0))
    except (TypeError, ValueError):
        ttl = 0
    if ttl > 0:
        os.environ["HERMES_LMSTUDIO_IDLE_TTL_SECONDS"] = str(ttl)
    else:
        os.environ.pop("HERMES_LMSTUDIO_IDLE_TTL_SECONDS", None)

    single = ls.get("single_chat_instance", True)
    if isinstance(single, str):
        single = single.strip().lower() not in {"0", "false", "no", "off"}
    if not single:
        return

    # * llm_selection.parallel_workers comes from digest_pipeline (config.yaml), not forced to 1.
    # * LM Studio UI MAX concurrent predictions=1 queues inference; Hermes may run 2 selection batches.
    os.environ["DIGEST_ORCHESTRATOR_PARALLEL_WORKERS"] = "1"
    dp = _load_digest_pipeline_config()
    assess = dp.get("assessment") if isinstance(dp.get("assessment"), dict) else {}
    os.environ["HERMES_DIGEST_ASSESS_MAX_CONCURRENT"] = "1"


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
    """Выставляет env для operational-каталога; возвращает путь к sources_operational_full.yaml."""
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
    # ! Single LM Studio GPU slot: serialize orchestrator events so concurrent
    # ! JIT loads do not spawn a second qwen instance (qwen:2). Pair with the
    # ! one-shot qwen pre-warm before the orchestrator.
    os.environ.setdefault("DIGEST_ORCHESTRATOR_PARALLEL_WORKERS", "1")
    os.environ.setdefault("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1")
    os.environ.setdefault("DIGEST_PUBLISH_BY_REGION", "1")
    os.environ.setdefault("DIGEST_EVENT_DELEGATE_SUBPROCESS", "1")
    os.environ.setdefault(
        "DIGEST_REGION_BLOCKS",
        "ukraine_line,middle_east,usa_nato,russia_internal,europe,cis,asia,africa,"
        "north_america,latin_america,oceania,other_world",
    )
    os.environ.setdefault(
        "DIGEST_REGION_BLOCK_ORDER",
        os.environ.get("DIGEST_REGION_BLOCKS", ""),
    )
    os.environ.setdefault("DIGEST_BLOCK_MIN_SIGNIFICANCE", "4")
    os.environ.setdefault("DIGEST_BLOCK_MIN_SIGNIFICANCE_WEEKLY", "3")
    os.environ.setdefault("DIGEST_BLOCK_MAX_EVENTS", "14")
    os.environ.setdefault("DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE", "7")
    os.environ.setdefault("DIGEST_GROUP_ASSESSMENT_VARIANTS", "1")
    # * Порог гуманитар/эпидем для africa: 3 (не наследуем устаревшее 5 из .env).
    os.environ["DIGEST_AFRICA_HUMANITARIAN_MIN_SIG"] = "3"
    os.environ.setdefault("DIGEST_BLOCKS_ASSEMBLY_MODE", "deterministic")
    os.environ.setdefault("DIGEST_BLOCKS_EDITORIAL", "0")
    os.environ.setdefault("DIGEST_BLOCKS_EDITORIAL_CRITIC", "0")
    os.environ.setdefault("DIGEST_QUALITY_RAG_VALIDATE", "1")
    os.environ.setdefault("DIGEST_PUBLISH_GATE", "1")
    os.environ.setdefault("DIGEST_BLOCKS_EDITORIAL_CRITIC_REGIONS", "ukraine_line,middle_east")
    os.environ.setdefault("DIGEST_BLOCKS_EDITORIAL_MIN_CHARS", "400")
    os.environ.setdefault("DIGEST_BLOCKS_EDITORIAL_MIN_CHARS_RUSSIA_INTERNAL", "150")
    os.environ.setdefault("DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS", "1")
    os.environ.setdefault("DIGEST_BLOCK_ONE_THESIS_PER_PARA", "1")
    os.environ.setdefault("DIGEST_EXPLODE_MULTI_TOPIC", "1")
    os.environ.setdefault("DIGEST_INPUT_HYGIENE", "1")
    os.environ.setdefault("DIGEST_SOURCES_STRICT", "1")
    os.environ.setdefault("DIGEST_SOURCES_STRICT_RESOLVE_BASE", "1")
    os.environ.setdefault("DIGEST_SOURCES_RELEVANCE_CHECK", "1")
    os.environ.setdefault("DIGEST_SOURCES_RELEVANCE_ORDER", "0")
    os.environ.setdefault("DIGEST_INTRO_FROM_ASSESSMENTS", "1")
    os.environ.setdefault("DIGEST_OKSM_MIN_EVENTS_OWN_MESSAGE", "2")
    if not os.environ.get("DIGEST_OPS_TELEGRAM_CHAT_ID"):
        os.environ.setdefault("DIGEST_OPS_TELEGRAM_CHAT_ID", "607040221")
    os.environ.setdefault("DIGEST_BLOCKS_ASSEMBLY_TIMEOUT_SEC", "3600")
    os.environ.setdefault("HERMES_HYBRID_LEMMATIZE_RU", "1")
    try:
        from quality_rollout_env import apply_collect_rollout_defaults  # noqa: WPS433

        apply_collect_rollout_defaults()
    except ImportError:
        pass
    # * Откат ужесточения 2026-06-04: после rollout, чтобы перебить phase2/3 и унаследованный env.
    os.environ["DIGEST_PRE_PUBLISH_CHECK"] = "0"
    os.environ["DIGEST_PUBLISH_GATE_STRICT"] = "0"
    os.environ.setdefault("DIGEST_CRON_GATE_SOFT", "1")
    os.environ.setdefault("DIGEST_PUBLISH_AFTER_PIPELINE", "0")
    _apply_ingest_queue_from_config()
    _apply_ingress_and_relevance_from_config(profile)
    # * Запевка читает DIGEST_WINDOW_HOURS; ingest — HERMES_DIGEST_WINDOW_HOURS.
    wh = os.environ.get("HERMES_DIGEST_WINDOW_HOURS", "").strip()
    if wh:
        os.environ.setdefault("DIGEST_WINDOW_HOURS", wh)
    return sources


def apply_llm_selection_defaults() -> None:
    """Общие дефолты LLM-selection (cron 05:30 / 17:30)."""
    _apply_lmstudio_from_config()
    dp = _load_digest_pipeline_config()
    llm_sel = dp.get("llm_selection") if isinstance(dp.get("llm_selection"), dict) else {}
    if llm_sel.get("parallel_workers") is not None:
        os.environ.setdefault(
            "HERMES_LLM_SELECTION_PARALLEL_WORKERS",
            str(int(llm_sel["parallel_workers"])),
        )
    os.environ.setdefault("HERMES_LLM_SELECTION_ENABLED", "1")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_STAGE_SEC", "1200")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_SIZE", "4")
    os.environ.setdefault("HERMES_LLM_SELECTION_PARALLEL_WORKERS", "4")
    os.environ.setdefault("HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC", "180")
    os.environ.setdefault("HERMES_LLM_SELECTION_MAX_RETRIES", "3")
    os.environ.setdefault("HERMES_LLM_NEEDS_REVIEW_MIN_SCORE", "0.55")
    os.environ.setdefault("HERMES_HYBRID_INCLUDE_THRESHOLD", "2.5")
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    os.environ.setdefault("HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS", "2")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_TTL_DAYS", "7")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_MAX_NEW_PER_DAY", "80")
    os.environ.setdefault("HERMES_DYNAMIC_KEYWORDS_REMOVE_AFTER_MISSES", "2")
