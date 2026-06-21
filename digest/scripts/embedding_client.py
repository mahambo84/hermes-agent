#!/usr/bin/env python3
"""Клиент LMStudio embeddings endpoint."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any


def _default_batch_size() -> int:
    raw = os.getenv("HERMES_EMBEDDING_BATCH_SIZE", "64").strip() or "64"
    try:
        return max(1, int(raw))
    except ValueError:
        return 64


def _ttl_extra() -> dict[str, Any]:
    """Idle TTL field for direct LM Studio embedding calls (ignored by the proxy)."""
    raw = os.getenv("HERMES_LMSTUDIO_IDLE_TTL_SECONDS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return {"ttl": int(raw)}
    return {}


def _embed_texts_single_batch(
    texts: list[str],
    base_url: str,
    model: str,
    timeout_sec: int = 12,
    retries: int = 2,
) -> dict[str, Any]:
    if not texts:
        return {"ok": True, "vectors": [], "latency_ms": 0, "error": None}
    url = base_url.rstrip("/") + "/embeddings"
    payload = {"model": model, "input": texts, **_ttl_extra()}
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    last_err = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
                if resp.status < 200 or resp.status >= 300:
                    last_err = f"http_status:{resp.status}"
                    continue
                raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
                data = raw.get("data") or []
                vectors = [d.get("embedding", []) for d in data]
                return {
                    "ok": len(vectors) == len(texts),
                    "vectors": vectors,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "error": None if len(vectors) == len(texts) else "vector_count_mismatch",
                }
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            last_err = str(exc)
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
    return {
        "ok": False,
        "vectors": [],
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": last_err or "embedding_request_failed",
    }


def embed_texts(
    texts: list[str],
    base_url: str,
    model: str,
    timeout_sec: int = 12,
    retries: int = 2,
    batch_size: int | None = None,
) -> dict[str, Any]:
    if not texts:
        return {
            "ok": True,
            "vectors": [],
            "latency_ms": 0,
            "error": None,
            "embedding_batches": 0,
            "embedding_texts_total": 0,
        }
    chunk_size = batch_size if batch_size is not None else _default_batch_size()
    started = time.perf_counter()
    all_vectors: list[list[float]] = []
    batch_index = 0
    for offset in range(0, len(texts), chunk_size):
        chunk = texts[offset : offset + chunk_size]
        result = _embed_texts_single_batch(
            texts=chunk,
            base_url=base_url,
            model=model,
            timeout_sec=timeout_sec,
            retries=retries,
        )
        batch_index += 1
        if not result.get("ok"):
            return {
                "ok": False,
                "vectors": all_vectors,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "error": f"batch_{batch_index - 1}:{result.get('error') or 'embedding_failed'}",
                "embedding_batches": batch_index,
                "embedding_texts_total": len(texts),
                "embedding_failed_at_offset": offset,
                "embedding_failed_batch_size": len(chunk),
            }
        all_vectors.extend(result.get("vectors") or [])
    return {
        "ok": len(all_vectors) == len(texts),
        "vectors": all_vectors,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": None if len(all_vectors) == len(texts) else "vector_count_mismatch",
        "embedding_batches": batch_index,
        "embedding_texts_total": len(texts),
    }
