#!/usr/bin/env python3
"""Проверка embedding-proxy (:8092) и LMStudio перед cron-сбором дайджеста."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

HERMES_HOME = os.environ.get("HERMES_HOME", "/home/maksim/.hermes")
DEFAULT_HEALTHZ = os.environ.get("HERMES_EMBEDDING_PROXY_HEALTHZ", "http://127.0.0.1:8092/healthz")
DEFAULT_EMBED_URL = os.environ.get("HERMES_EMBEDDING_BASE_URL", "http://127.0.0.1:8092/v1").rstrip("/")
DEFAULT_MODEL = os.environ.get("HERMES_EMBEDDING_MODEL", "text-embedding-mxbai-embed-large-v1")
SYSTEMD_UNIT = os.environ.get(
    "HERMES_EMBEDDING_PROXY_SYSTEMD_UNIT", "hermes-embedding-proxy.service"
)


def _http_json(url: str, *, method: str = "GET", body: dict | None = None, timeout_sec: float = 8) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
        raw = resp.read().decode("utf-8", errors="ignore")
        return json.loads(raw) if raw.strip() else {}


def _try_start_systemd_unit() -> dict[str, Any]:
    for cmd in (
        ["systemctl", "--user", "start", SYSTEMD_UNIT],
        ["systemctl", "start", SYSTEMD_UNIT],
    ):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0:
                return {"ok": True, "cmd": cmd}
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "systemctl_start_failed"}


def probe_healthz(healthz_url: str, timeout_sec: float) -> dict[str, Any]:
    try:
        payload = _http_json(healthz_url, timeout_sec=timeout_sec)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    primary = payload.get("primary") or {}
    runtime = payload.get("primary_runtime") or {}
    model = str(primary.get("model") or DEFAULT_MODEL)
    ok = (
        payload.get("status") == "ok"
        and bool(runtime.get("ok"))
        and bool(runtime.get("models_ok"))
        and bool(runtime.get("embeddings_ok"))
        and bool(runtime.get("model_in_catalog"))
    )
    return {
        "ok": ok,
        "healthz": payload,
        "model": model,
        "primary_base": primary.get("base"),
        "error": runtime.get("error"),
    }


def probe_embedding(embed_url: str, model: str, timeout_sec: float) -> dict[str, Any]:
    try:
        payload = _http_json(
            f"{embed_url}/embeddings",
            method="POST",
            body={"model": model, "input": ["digest preflight probe"]},
            timeout_sec=timeout_sec,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    data = payload.get("data") or []
    vectors = [row.get("embedding") for row in data if isinstance(row, dict)]
    dim = len(vectors[0]) if vectors and vectors[0] else 0
    return {
        "ok": bool(vectors) and dim > 0,
        "embedding_dim": dim,
        "vectors": len(vectors),
    }


def ensure_embedding_stack(
    *,
    healthz_url: str = DEFAULT_HEALTHZ,
    embed_url: str = DEFAULT_EMBED_URL,
    model: str = DEFAULT_MODEL,
    start_service: bool = True,
    wait_sec: float = 45,
    test_embed: bool = True,
) -> dict[str, Any]:
    if os.environ.get("HERMES_DIGEST_ENABLE_EMBEDDING", "1").strip() == "0":
        return {"ok": True, "skipped": True, "reason": "HERMES_DIGEST_ENABLE_EMBEDDING=0"}

    deadline = time.monotonic() + max(5, wait_sec)
    attempts: list[dict[str, Any]] = []
    last: dict[str, Any] = {"ok": False, "error": "not_probed"}

    while time.monotonic() < deadline:
        last = probe_healthz(healthz_url, timeout_sec=5)
        attempts.append({"phase": "healthz", **last})
        if last.get("ok"):
            break
        if start_service and attempts.count({"phase": "healthz"}) == 1:
            attempts.append({"phase": "systemd_start", **_try_start_systemd_unit()})
        time.sleep(2)

    if not last.get("ok"):
        return {
            "ok": False,
            "reason": "embedding_proxy_or_lmstudio_unavailable",
            "attempts": attempts,
            "healthz_url": healthz_url,
            "model": model,
        }

    embed_check: dict[str, Any] = {"ok": True, "skipped": True}
    if test_embed:
        embed_check = probe_embedding(embed_url, model, timeout_sec=25)
        if not embed_check.get("ok"):
            return {
                "ok": False,
                "reason": "embedding_test_failed",
                "healthz": last.get("healthz"),
                "embed_test": embed_check,
            }

    return {
        "ok": True,
        "healthz_url": healthz_url,
        "embed_url": embed_url,
        "model": model,
        "primary_base": last.get("primary_base"),
        "embed_test": embed_check,
        "attempts": attempts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ensure embedding proxy + LMStudio for digest cron")
    parser.add_argument("--healthz-url", default=DEFAULT_HEALTHZ)
    parser.add_argument("--embed-url", default=DEFAULT_EMBED_URL)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--no-start-service", action="store_true")
    parser.add_argument("--wait-sec", type=float, default=45)
    parser.add_argument("--no-test-embed", action="store_true")
    args = parser.parse_args()

    result = ensure_embedding_stack(
        healthz_url=args.healthz_url,
        embed_url=args.embed_url,
        model=args.model,
        start_service=not args.no_start_service,
        wait_sec=args.wait_sec,
        test_embed=not args.no_test_embed,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
