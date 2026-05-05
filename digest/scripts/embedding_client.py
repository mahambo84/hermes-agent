#!/usr/bin/env python3
"""Клиент LMStudio embeddings endpoint."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


def embed_texts(
    texts: list[str],
    base_url: str,
    model: str,
    timeout_sec: int = 12,
    retries: int = 2,
) -> dict[str, Any]:
    if not texts:
        return {"ok": True, "vectors": [], "latency_ms": 0, "error": None}
    url = base_url.rstrip("/") + "/embeddings"
    payload = {"model": model, "input": texts}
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
