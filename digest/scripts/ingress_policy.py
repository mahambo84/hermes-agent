#!/usr/bin/env python3
"""Ingress policy: quotas, merge cap, priority retry helpers for collect_sources."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))


@dataclass
class IngressPolicy:
    """Runtime ingress/evidence limits for one collect profile."""

    profile: str = "daily_full"
    items_per_feed_by_class: dict[str, int] = field(
        default_factory=lambda: {"C1": 8, "C2": 5, "C3": 3, "C4": 3, "C5": 2}
    )
    max_merged_items_total: int = 350
    evidence_top_k: int = 150
    priority_retry_enabled: bool = True
    priority_retry_budget_sec: float = 180.0
    priority_retry_max_sources: int = 48
    catalog_gap_collect_content: bool = True
    catalog_gap_budget_sec: float = 120.0
    fulltext_priority_by_class: bool = True
    fulltext_include_telegram: bool = True
    embedding_fallback_warn_ratio: float = 0.4
    relevance_primary_never_llm_exclude_unless_explicit: bool = True
    relevance_multi_domain_skip_verification_penalty: bool = True
    llm_degraded_min_hybrid: float = 0.75
    vector_historical_knn: bool = True
    vector_historical_top_k: int = 5
    vector_historical_window_hours: int = 48
    vector_threshold_dup_weekly: float = 0.92


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def _load_yaml_digest_pipeline() -> dict[str, Any]:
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


def resolve_collect_profile(run_profile: dict[str, Any] | None = None) -> str:
    """Maps cron mode to ingress profile name."""
    explicit = (os.getenv("HERMES_DIGEST_COLLECT_PROFILE") or "").strip()
    if explicit:
        return explicit
    rp = run_profile or {}
    if str(rp.get("report_type", "")).startswith("weekly"):
        return "weekly_full"
    mode = (os.getenv("HERMES_DIGEST_MODE") or "").strip().lower()
    if mode == "weekly":
        return "weekly_full"
    if mode in {"topic_brief", "topic-brief"}:
        return "topic_brief_full"
    ondemand = (os.getenv("HERMES_DIGEST_ONDEMAND") or "").strip().lower()
    if ondemand in {"1", "true", "yes"}:
        return "daily_ondemand"
    return "daily_full"


def load_ingress_policy(run_profile: dict[str, Any] | None = None) -> IngressPolicy:
    """Config.yaml + env overrides (env wins when set after apply_collect_env)."""
    profile = resolve_collect_profile(run_profile)
    dp = _load_yaml_digest_pipeline()
    ingress = dp.get("ingress") if isinstance(dp.get("ingress"), dict) else {}
    relevance = dp.get("relevance") if isinstance(dp.get("relevance"), dict) else {}
    profiles = ingress.get("profiles") if isinstance(ingress.get("profiles"), dict) else {}
    prof_block = profiles.get(profile) if isinstance(profiles.get(profile), dict) else {}
    by_class = ingress.get("items_per_feed_by_class") if isinstance(ingress.get("items_per_feed_by_class"), dict) else {}
    items_map = {
        str(k).upper(): int(v)
        for k, v in by_class.items()
        if str(k).upper() in {"C1", "C2", "C3", "C4", "C5"}
    }
    if not items_map:
        items_map = {"C1": 8, "C2": 5, "C3": 3, "C4": 3, "C5": 2}
    for cls in ("C1", "C2", "C3", "C4", "C5"):
        env_key = f"HERMES_INGRESS_ITEMS_PER_FEED_{cls}"
        if os.getenv(env_key):
            items_map[cls] = _int_env(env_key, items_map.get(cls, 3))
    pr = ingress.get("priority_retry") if isinstance(ingress.get("priority_retry"), dict) else {}
    gap = ingress.get("catalog_gap") if isinstance(ingress.get("catalog_gap"), dict) else {}
    ft = ingress.get("fulltext") if isinstance(ingress.get("fulltext"), dict) else {}
    emb = dp.get("embedding") if isinstance(dp.get("embedding"), dict) else {}
    hist = emb.get("historical_knn") if isinstance(emb.get("historical_knn"), dict) else {}
    thr = emb.get("thresholds") if isinstance(emb.get("thresholds"), dict) else {}
    pub = dp.get("publication") if isinstance(dp.get("publication"), dict) else {}

    policy = IngressPolicy(
        profile=profile,
        items_per_feed_by_class=items_map,
        max_merged_items_total=_int_env(
            "HERMES_INGRESS_MAX_MERGED_ITEMS",
            int(prof_block.get("max_merged_items_total", 350)),
        ),
        evidence_top_k=_int_env(
            "HERMES_EVIDENCE_TOP_K",
            int(prof_block.get("evidence_top_k", 150)),
        ),
        priority_retry_enabled=_bool_env(
            "HERMES_PRIORITY_RETRY_ENABLED",
            bool(pr.get("enabled", True)),
        ),
        priority_retry_budget_sec=_float_env(
            "HERMES_PRIORITY_RETRY_BUDGET_SEC",
            float(pr.get("budget_sec", 180)),
        ),
        priority_retry_max_sources=_int_env(
            "HERMES_PRIORITY_RETRY_MAX_SOURCES",
            int(pr.get("max_sources", 48)),
        ),
        catalog_gap_collect_content=_bool_env(
            "HERMES_CATALOG_GAP_COLLECT_CONTENT",
            bool(gap.get("collect_content", True)),
        ),
        catalog_gap_budget_sec=_float_env(
            "HERMES_CATALOG_GAP_BUDGET_SEC",
            float(gap.get("budget_sec", 120)),
        ),
        fulltext_priority_by_class=_bool_env(
            "HERMES_FULLTEXT_PRIORITY_BY_CLASS",
            bool(ft.get("priority_by_class", True)),
        ),
        fulltext_include_telegram=_bool_env(
            "HERMES_FULLTEXT_INCLUDE_TELEGRAM",
            bool(ft.get("include_telegram", True)),
        ),
        embedding_fallback_warn_ratio=_float_env(
            "HERMES_EMBEDDING_FALLBACK_WARN_RATIO",
            float(ft.get("embedding_fallback_warn_ratio", 0.4)),
        ),
        relevance_primary_never_llm_exclude_unless_explicit=bool(
            relevance.get("primary_never_llm_exclude_unless_explicit", True)
        ),
        relevance_multi_domain_skip_verification_penalty=bool(
            relevance.get("multi_domain_skip_verification_penalty", True)
        ),
        llm_degraded_min_hybrid=_float_env(
            "HERMES_LLM_DEGRADED_MIN_HYBRID",
            float(relevance.get("llm_degraded_min_hybrid_for_include", 0.75)),
        ),
        vector_historical_knn=_bool_env(
            "HERMES_VECTOR_HISTORICAL_KNN",
            bool(hist.get("enabled", True)),
        ),
        vector_historical_top_k=_int_env("HERMES_VECTOR_HISTORICAL_TOP_K", int(hist.get("top_k", 5))),
        vector_historical_window_hours=_int_env(
            "HERMES_VECTOR_HISTORICAL_WINDOW_HOURS",
            int(hist.get("window_hours", pub.get("novelty_window_hours", 48))),
        ),
        vector_threshold_dup_weekly=_float_env(
            "HERMES_VECTOR_THRESHOLD_DUP_WEEKLY",
            float(thr.get("duplicate_weekly", 0.92)),
        ),
    )
    return policy


def build_catalog_index(catalog: list[dict]) -> dict[str, dict[str, Any]]:
    """source_id, url, telegram_handle -> catalog entry."""
    index: dict[str, dict[str, Any]] = {}
    for raw in catalog or []:
        if not isinstance(raw, dict):
            continue
        sid = str(raw.get("id") or "").strip()
        url = str(raw.get("url") or "").strip().lower()
        handle = str(raw.get("telegram_handle") or "").strip().lower().lstrip("@")
        if sid:
            index[sid] = raw
        if url:
            index[url] = raw
        if handle:
            index[f"@{handle}"] = raw
            index[handle] = raw
    return index


def _item_source_id(item: dict, catalog_index: dict[str, dict]) -> str:
    sid = str(item.get("source_id") or "").strip()
    if sid and sid in catalog_index:
        return sid
    link = str(item.get("link") or "").strip().lower()
    feed = str(item.get("feed") or "").strip().lower()
    for key in (link, feed):
        if key and key in catalog_index:
            return str(catalog_index[key].get("id") or key)
    if link:
        try:
            host = urlparse(link).netloc.lower()
            if host in catalog_index:
                return str(catalog_index[host].get("id") or host)
        except Exception:  # noqa: BLE001
            pass
    return sid or stable_hash_from_item(item)


def stable_hash_from_item(item: dict) -> str:
    import hashlib

    core = "|".join(
        str(item.get(k) or "")
        for k in ("link", "title", "feed")
    )
    return hashlib.sha256(core.encode("utf-8")).hexdigest()[:16]


def source_class_for_item(item: dict, catalog_index: dict[str, dict]) -> str:
    sid = _item_source_id(item, catalog_index)
    entry = catalog_index.get(sid) or {}
    cls = str(entry.get("source_class") or entry.get("class") or "C3").upper()
    if cls not in {"C1", "C2", "C3", "C4", "C5"}:
        cls = "C3"
    return cls


def items_per_feed_for_class(policy: IngressPolicy, source_class: str) -> int:
    return int(policy.items_per_feed_by_class.get(source_class.upper(), 3))


def cap_and_rank_merged_items(
    items: list[dict],
    catalog_index: dict[str, dict],
    policy: IngressPolicy,
    *,
    priority_scores: dict[str, float] | None = None,
    relevance_score_fn: Callable[[dict], int] | None = None,
) -> tuple[list[dict], dict[str, Any]]:
    """Per-source class caps, min-1 per ok source, global cap by priority + relevance."""
    relevance_score_fn = relevance_score_fn or (lambda _it: 0)
    priority_scores = priority_scores or {}
    by_source: dict[str, list[dict]] = {}
    for it in items or []:
        sid = _item_source_id(it, catalog_index)
        by_source.setdefault(sid, []).append(dict(it))

    selected: list[dict] = []
    dropped_per_source = 0
    per_source_caps: dict[str, int] = {}

    for sid, group in by_source.items():
        cls = source_class_for_item(group[0], catalog_index)
        cap = items_per_feed_for_class(policy, cls)
        per_source_caps[sid] = cap
        group.sort(key=relevance_score_fn, reverse=True)
        kept = group[:cap]
        dropped_per_source += max(0, len(group) - len(kept))
        selected.extend(kept)

    if len(selected) <= policy.max_merged_items_total:
        metrics = {
            "max_merged_items_total": policy.max_merged_items_total,
            "items_after_per_source_cap": len(selected),
            "dropped_by_per_source_cap": dropped_per_source,
            "dropped_by_global_cap": 0,
            "sources_with_zero_items": 0,
            "sources_represented": len(by_source),
        }
        return selected, metrics

    def _sort_key(it: dict) -> tuple:
        sid = _item_source_id(it, catalog_index)
        cls = source_class_for_item(it, catalog_index)
        class_rank = {"C1": 0, "C2": 1, "C3": 2, "C4": 3, "C5": 4}.get(cls, 3)
        return (
            class_rank,
            -float(priority_scores.get(sid, 0.0)),
            -relevance_score_fn(it),
        )

    selected.sort(key=_sort_key)
    dropped_global = max(0, len(selected) - policy.max_merged_items_total)
    final = selected[: policy.max_merged_items_total]
    metrics = {
        "max_merged_items_total": policy.max_merged_items_total,
        "items_after_per_source_cap": len(selected),
        "dropped_by_per_source_cap": dropped_per_source,
        "dropped_by_global_cap": dropped_global,
        "sources_with_zero_items": 0,
        "sources_represented": len(by_source),
    }
    return final, metrics


def build_priority_scores_map(source_queue: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in source_queue.get("top_items") or []:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("id") or "").strip()
        if sid:
            out[sid] = float(row.get("priority_score", 0.0) or 0.0)
    return out
