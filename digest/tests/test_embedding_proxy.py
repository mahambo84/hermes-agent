"""
test_embedding_proxy.py — pytest для FastAPI-shim embedding_proxy (M4).

Покрытие:
* `_trim_normalize` приводит вектор к target_dim и L2-нормализует.
* `embeddings` endpoint при успешном LMStudio возвращает 1024 dim.
* При ошибке LMStudio переключается на OpenRouter (fallback).
* JSONL-лог получает корректную запись c provider/fallback/latency.
* `_wrap_response` сохраняет usage и подменяет provider.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

SERVICE_DIR = Path("/home/maksim/.hermes/services/embedding_proxy")
sys.path.insert(0, str(SERVICE_DIR))


@pytest.fixture(autouse=True)
def isolate_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    log_path = tmp_path / "embedding_proxy.log"
    monkeypatch.setenv("EMBEDDING_PROXY_LOG", str(log_path))
    import importlib

    app_mod = importlib.reload(importlib.import_module("app"))
    app_mod.LOG_PATH = log_path
    yield app_mod, log_path


def test_trim_normalize_to_target_dim(isolate_log):
    app_mod, _ = isolate_log
    raw = list(np.linspace(1.0, 2.0, num=2560, dtype=np.float32))
    out = app_mod._trim_normalize(raw, 1024)
    assert len(out) == 1024
    norm = float(np.linalg.norm(np.asarray(out)))
    assert abs(norm - 1.0) < 1e-4, f"L2-norm должен быть ~1.0, получен {norm}"


def test_trim_normalize_pads_short_vector(isolate_log):
    app_mod, _ = isolate_log
    raw = [1.0, 2.0, 3.0]
    out = app_mod._trim_normalize(raw, 1024)
    assert len(out) == 1024
    nonzero = sum(1 for v in out if v != 0)
    assert nonzero == 3


def test_lmstudio_success_returns_1024(isolate_log, monkeypatch: pytest.MonkeyPatch):
    app_mod, log_path = isolate_log
    fake_payload = {
        "data": [{"embedding": list(np.linspace(0.1, 0.3, num=2560, dtype=np.float32)), "index": 0}],
        "usage": {"prompt_tokens": 5, "total_tokens": 5},
    }

    async def fake_lm(inputs, request_model=None):
        return True, {"data": fake_payload, "latency_ms": 42}

    async def fake_or(inputs):
        raise AssertionError("OpenRouter не должен вызываться при успехе LMStudio")

    monkeypatch.setattr(app_mod, "_call_lmstudio", fake_lm)
    monkeypatch.setattr(app_mod, "_call_openrouter", fake_or)

    client = TestClient(app_mod.app)
    resp = client.post("/v1/embeddings", json={"model": "text-embedding-mxbai-embed-large-v1", "input": "test"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["_provider"] == "lmstudio"
    assert len(body["data"][0]["embedding"]) == 1024
    assert body["usage"]["prompt_tokens"] == 5
    log = log_path.read_text(encoding="utf-8")
    assert "lmstudio" in log
    assert '"fallback": false' in log


def test_lmstudio_fail_falls_back_to_openrouter(isolate_log, monkeypatch: pytest.MonkeyPatch):
    app_mod, log_path = isolate_log
    or_payload = {
        "data": [{"embedding": list(np.linspace(0.0, 0.5, num=1536, dtype=np.float32)), "index": 0}],
        "usage": {"prompt_tokens": 7, "total_tokens": 7},
    }

    async def fake_lm(inputs, request_model=None):
        return False, "lmstudio:500:internal"

    async def fake_or(inputs):
        return True, {"data": or_payload, "latency_ms": 80}

    monkeypatch.setattr(app_mod, "_call_lmstudio", fake_lm)
    monkeypatch.setattr(app_mod, "_call_openrouter", fake_or)

    client = TestClient(app_mod.app)
    resp = client.post("/v1/embeddings", json={"model": "text-embedding-mxbai-embed-large-v1", "input": "test"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["_provider"] == "openrouter"
    assert len(body["data"][0]["embedding"]) == 1024
    log_lines = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").strip().splitlines() if ln]
    assert any(ev.get("provider") == "openrouter" and ev.get("fallback") is True for ev in log_lines)


def test_both_providers_fail_returns_503(isolate_log, monkeypatch: pytest.MonkeyPatch):
    app_mod, log_path = isolate_log

    async def fake_lm(inputs, request_model=None):
        return False, "lmstudio_exception:ConnectTimeout:"

    async def fake_or(inputs):
        return False, "openrouter:429:rate_limit"

    monkeypatch.setattr(app_mod, "_call_lmstudio", fake_lm)
    monkeypatch.setattr(app_mod, "_call_openrouter", fake_or)

    client = TestClient(app_mod.app)
    resp = client.post("/v1/embeddings", json={"model": "text-embedding-mxbai-embed-large-v1", "input": "test"})
    assert resp.status_code == 503
    log_lines = [json.loads(ln) for ln in log_path.read_text(encoding="utf-8").strip().splitlines() if ln]
    assert any(ev.get("provider") == "none" for ev in log_lines)


def test_healthz_reports_target_dim(isolate_log):
    app_mod, _ = isolate_log
    client = TestClient(app_mod.app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["target_dim"] == 1024
    assert body["primary"]["provider"] == "lmstudio"
    assert body["fallback"]["provider"] == "openrouter"


def test_input_list_returns_multiple_vectors(isolate_log, monkeypatch: pytest.MonkeyPatch):
    app_mod, _ = isolate_log
    async def fake_lm(inputs, request_model=None):
        return True, {
            "data": {
                "data": [
                    {"embedding": list(np.linspace(0.1, 0.2, num=2560, dtype=np.float32)), "index": 0},
                    {"embedding": list(np.linspace(0.3, 0.4, num=2560, dtype=np.float32)), "index": 1},
                ],
                "usage": {"prompt_tokens": 10},
            },
            "latency_ms": 30,
        }

    monkeypatch.setattr(app_mod, "_call_lmstudio", fake_lm)
    client = TestClient(app_mod.app)
    resp = client.post("/v1/embeddings", json={"input": ["a", "b"]})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["data"]) == 2
    for item in body["data"]:
        assert len(item["embedding"]) == 1024
