"""
_vpn_proxy.py — общий хелпер для proxy-aware fetch (L4).

Любой компонент пайплайна (web_render, collect_sources, aggregator
adapters) использует `current_proxy()` чтобы узнать, активен ли сейчас
SOCKS5-туннель XRay (или внешнего AmneziaVPN GUI) и куда направлять
исходящий трафик.

Поддерживаемые backend в `vpn_proxy.json`:

* `xray`                 — self-managed xray (есть `socks5` и `http`),
* `external_amnezia_gui` — внешний AmneziaVPN GUI клиент (есть `socks5`,
                           `http=null`); GUI обычно работает в режиме
                           full-tunnel TUN, но мы всё равно явно
                           проксируем Playwright/requests, чтобы
                           гарантировать отсутствие DNS-leak,
* `awg`                  — AmneziaWG TUN-интерфейс на уровне ОС;
                           прокси не нужен, фетчеры работают напрямую.

API:
    current_proxy(ttl_seconds=30) -> dict | None
    proxy_dict_for_requests() -> dict
    proxy_url_for_playwright() -> str | None
    proxy_env_dict() -> dict[str, str]
    has_socks5_proxy() -> bool         # xray | external_amnezia_gui
    is_xray_active() -> bool           # ! self-managed xray (для совместимости)
    is_awg_active() -> bool
    is_external_amnezia_active() -> bool
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

PROXY_FILE = Path(
    os.environ.get(
        "HERMES_VPN_PROXY_FILE",
        "/home/maksim/.hermes/digest/runtime/vpn_proxy.json",
    )
)

_CACHE: dict[str, Any] = {"ts": 0.0, "value": None}


def _read_raw() -> dict | None:
    if not PROXY_FILE.exists():
        return None
    try:
        return json.loads(PROXY_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def current_proxy(ttl_seconds: float = 30.0) -> dict | None:
    """Возвращает payload из vpn_proxy.json или None.

    * Для backend=xray в payload присутствуют ключи socks5/http.
    * Для backend=awg прокси не нужен — функция вернёт payload, но
      потребители должны проверить backend и игнорировать proxy URL.
    """
    now = time.monotonic()
    cached = _CACHE.get("value")
    if cached is not None and (now - _CACHE.get("ts", 0.0)) < ttl_seconds:
        return cached
    value = _read_raw()
    _CACHE["value"] = value
    _CACHE["ts"] = now
    return value


def reset_cache() -> None:
    """Принудительно сбросить кеш (для тестов)."""
    _CACHE["value"] = None
    _CACHE["ts"] = 0.0


# * Backend-ы, которые экспонируют SOCKS5 на localhost; для них нужно
#   явно проксировать клиентов (Playwright, requests, urllib).
_SOCKS_BACKENDS = {"xray", "external_amnezia_gui"}


def proxy_url_for_playwright() -> str | None:
    """Playwright принимает один URL (socks5 или http).

    * Для self-managed xray — предпочитаем http (в Playwright HTTP-прокси
      работает стабильнее с auth и keep-alive).
    * Для external_amnezia_gui — только socks5 (GUI не отдаёт http-вход).
    """
    payload = current_proxy()
    if not payload or payload.get("backend") not in _SOCKS_BACKENDS:
        return None
    return payload.get("http") or payload.get("socks5")


def proxy_dict_for_requests() -> dict:
    """Формат `requests` / `httpx` для параметра proxies.

    * Для self-managed xray — http://127.0.0.1:10809 для http и https.
    * Для external_amnezia_gui — socks5h://127.0.0.1:10808 (вариант 'h'
      гарантирует, что DNS тоже идёт через прокси, без leak).
    """
    payload = current_proxy()
    if not payload or payload.get("backend") not in _SOCKS_BACKENDS:
        return {}
    http = payload.get("http")
    if http:
        return {"http": http, "https": http}
    socks5 = payload.get("socks5")
    if not socks5:
        return {}
    socks5h = socks5.replace("socks5://", "socks5h://", 1)
    return {"http": socks5h, "https": socks5h}


def proxy_env_dict() -> dict[str, str]:
    """Переменные окружения для subprocess-вызовов (curl, xray, etc.)."""
    payload = current_proxy()
    if not payload or payload.get("backend") not in _SOCKS_BACKENDS:
        return {}
    http = payload.get("http")
    socks5 = payload.get("socks5")
    if http:
        return {"HTTP_PROXY": http, "HTTPS_PROXY": http, "ALL_PROXY": socks5 or http}
    if socks5:
        socks5h = socks5.replace("socks5://", "socks5h://", 1)
        return {"HTTP_PROXY": socks5h, "HTTPS_PROXY": socks5h, "ALL_PROXY": socks5}
    return {}


def has_socks5_proxy() -> bool:
    """True если активен любой backend с SOCKS5/HTTP-входом (xray или GUI)."""
    payload = current_proxy()
    return bool(payload and payload.get("backend") in _SOCKS_BACKENDS)


def is_xray_active() -> bool:
    """Только self-managed xray (для обратной совместимости)."""
    payload = current_proxy()
    return bool(payload and payload.get("backend") == "xray")


def is_external_amnezia_active() -> bool:
    payload = current_proxy()
    return bool(payload and payload.get("backend") == "external_amnezia_gui")


def is_awg_active() -> bool:
    payload = current_proxy()
    return bool(payload and payload.get("backend") == "awg")
