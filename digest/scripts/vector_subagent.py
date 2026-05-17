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


def _build_embedding_text(event: dict[str, Any]) -> tuple[str, str]:
    title = _normalize_text(event.get("title"))
    source_feed = _normalize_text(event.get("source_feed"))
    full_text = _normalize_text(event.get("full_text"))
    body = _normalize_text(event.get("body"))
    candidate_text = full_text or body
    if candidate_text and len(candidate_text) >= max(40, VECTOR_FULLTEXT_MIN_CHARS):
        clipped = candidate_text[: max(200, VECTOR_FULLTEXT_MAX_CHARS)]
        return f"{title}. {clipped}".strip(), "full_text"
    # * Fallback на прежний режим, если полный текст недоступен.
    return f"{title}. {source_feed}".strip(), "title_feed"


def _embedding_input_metrics(fulltext_count: int, fallback_count: int) -> dict[str, Any]:
    return {
        "embedding_input_mode": "title_plus_fulltext",
        "embedding_input_fulltext_count": fulltext_count,
        "embedding_input_fallback_count": fallback_count,
        "embedding_input_fulltext_max_chars": VECTOR_FULLTEXT_MAX_CHARS,
    }


def run_vector_stage(
    events: list[dict[str, Any]],
    lmstudio_base_url: str,
    embedding_model: str,
    timeout_sec: int = 12,
    retries: int = 2,
    threshold_dup: float = 0.94,
    threshold_update: float = 0.86,
    enable: bool = True,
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
    store = VectorStore(
        db_path=Path("/home/maksim/.hermes/digest/runtime/vector_index.duckdb"),
        parquet_dir=Path("/home/maksim/.hermes/digest/runtime/parquet"),
    )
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
        "store": store_result,
    }
