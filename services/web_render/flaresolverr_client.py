"""Тонкий клиент для FlareSolverr (Cloudflare jschl bypass).

* FlareSolverr слушает на 127.0.0.1:8191 (см. ~/flaresolverr/docker-compose.yml).
* API: POST / с JSON {cmd: 'request.get', url, maxTimeout}.
* Ответ содержит final HTML после прохождения jschl, cookies, user_agent.

Используется в web_render через flaresolverr_request().
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

import httpx


FLARE_URL = os.environ.get("FLARESOLVERR_URL", "http://127.0.0.1:8191/v1")
DEFAULT_TIMEOUT_S = 60


@dataclass
class FlareResponse:
    ok: bool
    status: int
    final_url: str
    html: str
    user_agent: str | None = None
    cookies: list[dict[str, Any]] | None = None
    elapsed_ms: int = 0
    error: str | None = None


async def flaresolverr_request(
    url: str,
    *,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    flare_url: str = FLARE_URL,
) -> FlareResponse:
    """Отправить URL в FlareSolverr и вернуть результат."""
    started = time.monotonic()
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": timeout_s * 1000,
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_s + 5) as client:
            resp = await client.post(flare_url, json=payload)
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return FlareResponse(
            ok=False,
            status=599,
            final_url=url,
            html="",
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error=f"flare_request_failed: {exc}",
        )

    elapsed_ms = int((time.monotonic() - started) * 1000)
    if data.get("status") != "ok":
        return FlareResponse(
            ok=False,
            status=599,
            final_url=url,
            html="",
            elapsed_ms=elapsed_ms,
            error=str(data.get("message", data)),
        )
    solution = data.get("solution") or {}
    return FlareResponse(
        ok=True,
        status=int(solution.get("status", 200)),
        final_url=solution.get("url", url),
        html=solution.get("response", ""),
        user_agent=solution.get("userAgent"),
        cookies=solution.get("cookies", []),
        elapsed_ms=elapsed_ms,
    )
