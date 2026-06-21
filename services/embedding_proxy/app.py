"""
embedding_proxy/app.py — OpenAI-compatible embeddings shim для Honcho (M2).

* Принимает POST /v1/embeddings от Honcho-deriver/api контейнеров.
* Маршрутизирует запрос:
    primary  -> LMStudio   (mxbai-embed-large-v1, native 1024 dim)
    fallback -> OpenRouter (text-embedding-3-small, native 1536 dim)
* Гарантирует на выходе ровно 1024 dim:
    - LMStudio даёт 1024 как есть + L2-normalize.
    - OpenRouter даёт 1536 → trim до 1024 + L2-normalize.
* Все запросы фиксируются в JSONL `runtime/embedding_proxy.log`.

Endpoints:
    GET  /healthz          — статус и инфо о бэкендах.
    POST /v1/embeddings    — OpenAI-compat (только основные поля).
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("hermes.embedding_proxy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

LMSTUDIO_BASE = os.environ.get("LMSTUDIO_BASE_URL", "http://192.168.2.107:1234/v1")
LMSTUDIO_MODEL = os.environ.get("LMSTUDIO_EMBEDDING_MODEL", "text-embedding-mxbai-embed-large-v1")
LMSTUDIO_TIMEOUT = float(os.environ.get("LMSTUDIO_TIMEOUT_SEC", "20"))
# * Idle TTL (seconds) injected into LM Studio embedding requests so the embedding model
# * auto-unloads after inactivity, freeing the shared GPU. 0/unset = disabled (no TTL).
try:
    LMSTUDIO_IDLE_TTL = int(os.environ.get("LMSTUDIO_IDLE_TTL_SECONDS", "0") or "0")
except ValueError:
    LMSTUDIO_IDLE_TTL = 0
LMSTUDIO_HEALTH_TIMEOUT = float(os.environ.get("LMSTUDIO_HEALTH_TIMEOUT_SEC", "3"))
LMSTUDIO_HEALTH_INPUT = os.environ.get("LMSTUDIO_HEALTH_INPUT", "healthz probe")

OPENROUTER_BASE = os.environ.get("OPENROUTER_EMBEDDING_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_EMBEDDING_MODEL", "openai/text-embedding-3-small")
OPENROUTER_TIMEOUT = float(os.environ.get("OPENROUTER_TIMEOUT_SEC", "30"))

TARGET_DIM = int(os.environ.get("EMBEDDING_TARGET_DIM", "1024"))

LOG_PATH = Path(os.environ.get(
    "EMBEDDING_PROXY_LOG",
    "/home/maksim/.hermes/digest/runtime/embedding_proxy.log",
))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _trim_normalize(vec: list[float], target: int) -> list[float]:
    arr = np.asarray(vec, dtype=np.float32)
    if arr.shape[0] > target:
        arr = arr[:target]
    elif arr.shape[0] < target:
        # ! Если модель отдала меньше TARGET_DIM — паддим нулями (редкий случай).
        pad = np.zeros(target - arr.shape[0], dtype=np.float32)
        arr = np.concatenate([arr, pad])
    norm = np.linalg.norm(arr)
    if norm > 0:
        arr = arr / norm
    return arr.astype(np.float32).tolist()


def _log_event(payload: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": _now_iso(), **payload}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _lmstudio_embed_body(model: str, inputs: list[str]) -> dict[str, Any]:
    """Build the LM Studio embeddings payload, adding ``ttl`` when idle TTL is enabled."""
    body: dict[str, Any] = {"model": model, "input": inputs}
    if LMSTUDIO_IDLE_TTL > 0:
        body["ttl"] = LMSTUDIO_IDLE_TTL
    return body


def _classify_provider_error(raw_error: str | None) -> str:
    if not raw_error:
        return "unknown"
    lowered = raw_error.lower()
    if "connecttimeout" in lowered or "timeout" in lowered:
        return "connect_timeout"
    if "no models loaded" in lowered:
        return "no_models_loaded"
    if "model" in lowered and "not found" in lowered:
        return "bad_model_id"
    if "lmstudio:500" in lowered or "internal server error" in lowered:
        return "upstream_500"
    if "openrouter_key_missing" in lowered:
        return "fallback_key_missing"
    return "upstream_error"


class EmbeddingRequest(BaseModel):
    model: str | None = Field(default=None)
    input: Any
    encoding_format: str | None = Field(default=None)
    dimensions: int | None = Field(default=None)
    user: str | None = Field(default=None)


def _normalize_inputs(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    raise HTTPException(status_code=400, detail="input must be string or list of strings")


async def _call_lmstudio(inputs: list[str], *, request_model: str | None = None) -> tuple[bool, dict | str]:
    body = _lmstudio_embed_body(request_model or LMSTUDIO_MODEL, inputs)
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=LMSTUDIO_TIMEOUT) as client:
            resp = await client.post(f"{LMSTUDIO_BASE}/embeddings", json=body)
        latency = int((time.monotonic() - started) * 1000)
        if resp.status_code >= 400:
            return False, f"lmstudio:{resp.status_code}:{resp.text[:200]}"
        data = resp.json()
        return True, {"data": data, "latency_ms": latency}
    except Exception as exc:  # noqa: BLE001
        return False, f"lmstudio_exception:{type(exc).__name__}:{exc}"


async def _probe_lmstudio_upstream() -> dict:
    status: dict[str, Any] = {
        "ok": False,
        "models_ok": False,
        "embeddings_ok": False,
        "model_in_catalog": False,
        "error": None,
    }
    try:
        async with httpx.AsyncClient(timeout=LMSTUDIO_HEALTH_TIMEOUT) as client:
            models_resp = await client.get(f"{LMSTUDIO_BASE}/models")
            if models_resp.status_code >= 400:
                status["error"] = f"models_http_{models_resp.status_code}"
                return status
            status["models_ok"] = True
            models_data = models_resp.json().get("data") or []
            model_ids = [item.get("id") for item in models_data if isinstance(item, dict)]
            status["model_in_catalog"] = LMSTUDIO_MODEL in model_ids

            embed_resp = await client.post(
                f"{LMSTUDIO_BASE}/embeddings",
                json=_lmstudio_embed_body(LMSTUDIO_MODEL, [LMSTUDIO_HEALTH_INPUT]),
            )
            if embed_resp.status_code >= 400:
                body = embed_resp.text[:200]
                status["error"] = f"embeddings_http_{embed_resp.status_code}:{body}"
                return status
            status["embeddings_ok"] = True
            status["ok"] = True
            return status
    except Exception as exc:  # noqa: BLE001
        status["error"] = f"probe_exception:{type(exc).__name__}:{exc}"
        return status


async def _call_openrouter(inputs: list[str]) -> tuple[bool, dict | str]:
    if not OPENROUTER_KEY:
        return False, "openrouter_key_missing"
    body = {"model": OPENROUTER_MODEL, "input": inputs}
    headers = {"Authorization": f"Bearer {OPENROUTER_KEY}"}
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=OPENROUTER_TIMEOUT) as client:
            resp = await client.post(f"{OPENROUTER_BASE}/embeddings", json=body, headers=headers)
        latency = int((time.monotonic() - started) * 1000)
        if resp.status_code >= 400:
            return False, f"openrouter:{resp.status_code}:{resp.text[:200]}"
        data = resp.json()
        return True, {"data": data, "latency_ms": latency}
    except Exception as exc:  # noqa: BLE001
        return False, f"openrouter_exception:{type(exc).__name__}:{exc}"


def _wrap_response(provider_resp: dict, *, provider: str, target_dim: int, model: str | None) -> dict:
    """Trim+normalize всех векторов и собирает OpenAI-формат."""
    items_in = provider_resp.get("data") or []
    items_out: list[dict] = []
    for idx, item in enumerate(items_in):
        emb = item.get("embedding") or []
        normalized = _trim_normalize(emb, target_dim)
        items_out.append({
            "object": "embedding",
            "index": item.get("index", idx),
            "embedding": normalized,
        })
    usage = provider_resp.get("usage") or {"prompt_tokens": 0, "total_tokens": 0}
    return {
        "object": "list",
        "data": items_out,
        "model": model or LMSTUDIO_MODEL,
        "usage": usage,
        "_provider": provider,
    }


app = FastAPI(title="Hermes embedding proxy", version="1.0")


@app.get("/healthz")
async def healthz() -> dict:
    lmstudio_probe = await _probe_lmstudio_upstream()
    return {
        "status": "ok",
        "primary": {"provider": "lmstudio", "base": LMSTUDIO_BASE, "model": LMSTUDIO_MODEL},
        "primary_runtime": lmstudio_probe,
        "fallback": {
            "provider": "openrouter",
            "base": OPENROUTER_BASE,
            "model": OPENROUTER_MODEL,
            "key_set": bool(OPENROUTER_KEY),
        },
        "target_dim": TARGET_DIM,
    }


@app.post("/v1/embeddings")
async def embeddings(req: EmbeddingRequest) -> dict:
    inputs = _normalize_inputs(req.input)
    target_dim = req.dimensions or TARGET_DIM
    char_count = sum(len(s) for s in inputs)
    request_model = req.model or LMSTUDIO_MODEL

    ok, lm_payload = await _call_lmstudio(inputs, request_model=request_model)
    if ok and isinstance(lm_payload, dict):
        out = _wrap_response(lm_payload["data"], provider="lmstudio", target_dim=target_dim, model=request_model)
        _log_event({
            "provider": "lmstudio",
            "input_count": len(inputs),
            "input_chars": char_count,
            "latency_ms": lm_payload.get("latency_ms"),
            "fallback": False,
            "error_category": "none",
        })
        return out

    logger.warning("LMStudio failed (%s); falling back to OpenRouter", lm_payload)
    ok2, or_payload = await _call_openrouter(inputs)
    if ok2 and isinstance(or_payload, dict):
        out = _wrap_response(or_payload["data"], provider="openrouter", target_dim=target_dim, model=request_model)
        _log_event({
            "provider": "openrouter",
            "input_count": len(inputs),
            "input_chars": char_count,
            "latency_ms": or_payload.get("latency_ms"),
            "fallback": True,
            "lmstudio_error": str(lm_payload)[:200],
            "error_category": _classify_provider_error(str(lm_payload)),
        })
        return out

    _log_event({
        "provider": "none",
        "input_count": len(inputs),
        "input_chars": char_count,
        "fallback": True,
        "error": f"both_providers_failed:{lm_payload}|{or_payload}",
        "error_category": _classify_provider_error(str(lm_payload)),
    })
    raise HTTPException(
        status_code=503,
        detail={"error": "both_providers_failed", "lmstudio": str(lm_payload), "openrouter": str(or_payload)},
    )
