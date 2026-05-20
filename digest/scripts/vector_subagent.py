#!/usr/bin/env python3
"""Векторный подэтап конвейера: embeddings + clustering + store."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from embedding_client import embed_texts
from vector_clustering import cluster_vectors
from vector_store import VectorStore


VECTOR_FULLTEXT_MAX_CHARS = int(os.getenv("HERMES_VECTOR_FULLTEXT_MAX_CHARS", "1400").strip() or "1400")
VECTOR_FULLTEXT_MIN_CHARS = int(os.getenv("HERMES_VECTOR_FULLTEXT_MIN_CHARS", "120").strip() or "120")
EMBEDDING_BATCH_SIZE = int(os.getenv("HERMES_EMBEDDING_BATCH_SIZE", "64").strip() or "64")


def _normalize_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _x_status_id_from_url(url: str) -> str | None:
    import re

    m = re.search(r"/status/(\d+)", _normalize_text(url), re.IGNORECASE)
    return m.group(1) if m else None


def _relax_x_status_duplicate_flags(
    events: list[dict[str, Any]],
    clustering: dict[str, Any],
) -> dict[str, Any]:
    """Stub-embedding разных постов X (разный status id) не помечаем in-run дубликатами."""
    if os.getenv("HERMES_VECTOR_RELAX_X_STATUS_DEDUP", "1").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }:
        return clustering
    event_meta = {str(e.get("event_id")): e for e in events}
    duplicate_flags = dict(clustering.get("duplicate_flags") or {})
    neighbors = clustering.get("neighbors") or {}
    for eid, flagged in list(duplicate_flags.items()):
        if not flagged:
            continue
        ev = event_meta.get(eid, {})
        sid_a = _x_status_id_from_url(str(ev.get("source_url") or ""))
        if not sid_a:
            continue
        nb = neighbors.get(eid) or []
        if not nb:
            duplicate_flags[eid] = False
            continue
        other = event_meta.get(str(nb[0].get("event_id")), {})
        sid_b = _x_status_id_from_url(str(other.get("source_url") or ""))
        if sid_b and sid_a != sid_b:
            duplicate_flags[eid] = False
    clustering["duplicate_flags"] = duplicate_flags
    return clustering


def _build_embedding_text(event: dict[str, Any]) -> tuple[str, str]:
    source_url = _normalize_text(event.get("source_url"))
    source_feed = _normalize_text(event.get("source_feed"))
    try:
        from x_content_quality import build_x_embedding_text

        return build_x_embedding_text(
            title=_normalize_text(event.get("title")),
            body=_normalize_text(event.get("body")),
            full_text=_normalize_text(event.get("full_text")),
            source_url=source_url,
            source_feed=source_feed,
            min_fulltext_chars=max(40, VECTOR_FULLTEXT_MIN_CHARS),
        )
    except ImportError:
        title = _normalize_text(event.get("title"))
        status_id = _x_status_id_from_url(source_url)
        status_prefix = f" status:{status_id}" if status_id else ""
        if status_id or "/status/" in source_url:
            return f"{title}.{status_prefix} {source_url or source_feed}".strip(), "title_feed"
        return f"{title}. {source_feed}".strip(), "title_feed"


def _embedding_input_metrics(fulltext_count: int, fallback_count: int) -> dict[str, Any]:
    return {
        "embedding_input_mode": "title_plus_fulltext",
        "embedding_input_fulltext_count": fulltext_count,
        "embedding_input_fallback_count": fallback_count,
        "embedding_input_fulltext_max_chars": VECTOR_FULLTEXT_MAX_CHARS,
    }


def _vector_store_paths() -> tuple[Path, Path]:
    db = os.getenv(
        "HERMES_VECTOR_DUCKDB_PATH",
        "/home/maksim/.hermes/digest/runtime/vector_index.duckdb",
    ).strip()
    parquet = os.getenv(
        "HERMES_VECTOR_PARQUET_DIR",
        "/home/maksim/.hermes/digest/runtime/parquet",
    ).strip()
    return Path(db), Path(parquet)


def _merge_historical_neighbors(
    clustering: dict[str, Any],
    historical: dict[str, list[dict[str, Any]]],
    threshold_dup: float,
) -> dict[str, Any]:
    neighbors = dict(clustering.get("neighbors") or {})
    duplicate_flags = dict(clustering.get("duplicate_flags") or {})
    for eid, hist_rows in historical.items():
        if not hist_rows:
            continue
        merged = list(neighbors.get(eid, []))
        for row in hist_rows:
            merged.append(row)
        merged.sort(key=lambda x: float(x.get("similarity", 0.0)), reverse=True)
        neighbors[eid] = merged[:8]
        top_sim = float(hist_rows[0].get("similarity", 0.0) or 0.0)
        if top_sim >= threshold_dup:
            duplicate_flags[eid] = True
    clustering["neighbors"] = neighbors
    clustering["duplicate_flags"] = duplicate_flags
    clustering["historical_neighbors_merged"] = sum(1 for v in historical.values() if v)
    return clustering


def run_vector_stage(
    events: list[dict[str, Any]],
    lmstudio_base_url: str,
    embedding_model: str,
    timeout_sec: int = 12,
    retries: int = 2,
    threshold_dup: float = 0.94,
    threshold_update: float = 0.86,
    enable: bool = True,
    *,
    historical_knn: bool = True,
    historical_window_hours: int = 48,
    historical_top_k: int = 5,
) -> dict[str, Any]:
    if not enable or not events:
        return {"enabled": enable, "ok": False, "reason": "disabled_or_empty"}
    texts: list[str] = []
    fulltext_count = 0
    fallback_count = 0
    for event in events:
        text, mode = _build_embedding_text(event)
        texts.append(text)
        if mode == "full_text":
            fulltext_count += 1
        else:
            fallback_count += 1
    input_metrics = _embedding_input_metrics(fulltext_count, fallback_count)
    emb = embed_texts(
        texts=texts,
        base_url=lmstudio_base_url,
        model=embedding_model,
        timeout_sec=timeout_sec,
        retries=retries,
        batch_size=EMBEDDING_BATCH_SIZE,
    )
    if not emb.get("ok"):
        return {
            "enabled": True,
            "ok": False,
            "reason": emb.get("error") or "embedding_failed",
            "latency_ms": emb.get("latency_ms", 0),
            "embedding_error": emb.get("error"),
            "embedding_batches": int(emb.get("embedding_batches", 0) or 0),
            "embedding_texts_total": int(emb.get("embedding_texts_total", len(texts)) or len(texts)),
            "embedding_failed_at_offset": emb.get("embedding_failed_at_offset"),
            **input_metrics,
        }
    event_ids = [str(e.get("event_id")) for e in events]
    vectors = emb.get("vectors", [])
    clustering = cluster_vectors(
        event_ids,
        vectors,
        threshold_dup=threshold_dup,
        threshold_update=threshold_update,
    )
    clustering = _relax_x_status_duplicate_flags(events, clustering)
    db_path, parquet_dir = _vector_store_paths()
    store = VectorStore(db_path=db_path, parquet_dir=parquet_dir)
    historical: dict[str, list[dict[str, Any]]] = {}
    if historical_knn and os.getenv("HERMES_VECTOR_HISTORICAL_KNN", "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }:
        historical = store.query_historical_neighbors(
            event_ids,
            vectors,
            embedding_model=embedding_model,
            window_hours=historical_window_hours,
            top_k=historical_top_k,
            min_similarity=threshold_update,
        )
        clustering = _merge_historical_neighbors(clustering, historical, threshold_dup)
        clustering = _relax_x_status_duplicate_flags(events, clustering)
    store_result = store.upsert_batch(
        events=events,
        vectors=vectors,
        embedding_model=embedding_model,
        embedding_version="v1",
        neighbors=clustering.get("neighbors", {}),
    )
    return {
        "enabled": True,
        "ok": True,
        "latency_ms": emb.get("latency_ms", 0),
        "embedding_dim": len(vectors[0]) if vectors else 0,
        "embedding_model": embedding_model,
        "embedding_timeout_sec": timeout_sec,
        "embedding_retries": retries,
        "embedding_batches": int(emb.get("embedding_batches", 0) or 0),
        "embedding_texts_total": int(emb.get("embedding_texts_total", len(texts)) or len(texts)),
        "threshold_dup": threshold_dup,
        "threshold_update": threshold_update,
        **input_metrics,
        "clustering": clustering,
        "historical_knn": historical_knn,
        "historical_neighbors_found": sum(len(v) for v in historical.values()),
        "store": store_result,
    }
