#!/usr/bin/env python3
"""Векторный подэтап конвейера: embeddings + clustering + store."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from embedding_client import embed_texts
from vector_clustering import cluster_vectors
from vector_store import VectorStore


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
    texts = [f"{e.get('title', '')}. {e.get('source_feed', '')}" for e in events]
    emb = embed_texts(
        texts=texts,
        base_url=lmstudio_base_url,
        model=embedding_model,
        timeout_sec=timeout_sec,
        retries=retries,
    )
    if not emb.get("ok"):
        return {
            "enabled": True,
            "ok": False,
            "reason": emb.get("error") or "embedding_failed",
            "latency_ms": emb.get("latency_ms", 0),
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
        "threshold_dup": threshold_dup,
        "threshold_update": threshold_update,
        "clustering": clustering,
        "store": store_result,
    }
