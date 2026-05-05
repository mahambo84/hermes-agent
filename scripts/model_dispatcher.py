#!/usr/bin/env python3
"""
Диспетчер провайдеров моделей для дайджеста.

* Цепочка fallback: LMStudio -> GigaChat -> OpenRouter
* Согласовано с config.yaml > digest_pipeline.model_dispatcher.provider_priority.
* Авто-возврат на локальный провайдер при восстановлении.
* Circuit breaker: если primary падает burst-серией, делаем cooldown
  (CIRCUIT_OPEN_MIN), не пробуем primary всё это время.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


STATE_DIR = Path("/home/maksim/.hermes/digest/runtime")
STATE_FILE = STATE_DIR / "model_dispatcher_state.json"

UNAVAILABLE_TIMEOUT_MIN = 20
ERROR_BURST_WINDOW_MIN = 5
ERRORS_TO_SWITCH = 5
# * Circuit breaker: после серии ошибок primary спим CIRCUIT_OPEN_MIN минут.
CIRCUIT_OPEN_MIN = 10


@dataclass
class Provider:
    name: str
    base_url: str | None


# ! Порядок фиксирован: LMStudio (primary) -> GigaChat -> OpenRouter (cloud fallback).
# ! Должен совпадать с digest_pipeline.model_dispatcher.provider_priority в config.yaml.
PROVIDERS = [
    Provider("custom:lmstudio", "http://192.168.2.107:1234/v1"),
    Provider("GigaChat", "http://localhost:8080/v1"),
    Provider("OpenRouter", "https://openrouter.ai/api/v1"),
]
QUALITY_CRITICAL_STAGES = {
    "chief_editor",
    "style_editor",
    "terminology_editor",
    "main_thesis",
    "weekly_scenarios",
}
EMBEDDING_STAGE = "embedding"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts)


def check_provider_health(provider: Provider, timeout_sec: int = 4) -> bool:
    if not provider.base_url:
        return False
    url = provider.base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, ValueError):
        return False


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {
            "active_provider": "custom:lmstudio",
            "history": [],
            "last_local_healthy_at": None,
            "last_switch_at": None,
            "switch_reason": None,
        }
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def append_history(state: dict, provider: str, ok: bool) -> None:
    entry = {"at": iso(now_utc()), "provider": provider, "ok": ok}
    state.setdefault("history", []).append(entry)
    # Храним только последние 200 записей
    state["history"] = state["history"][-200:]


def failures_in_window(state: dict, provider: str, window_minutes: int) -> int:
    threshold = now_utc() - timedelta(minutes=window_minutes)
    count = 0
    for h in state.get("history", []):
        if h.get("provider") != provider:
            continue
        ts = parse_ts(h.get("at"))
        if not ts or ts < threshold:
            continue
        if not h.get("ok", False):
            count += 1
    return count


def pick_fallback(current_name: str) -> str:
    names = [p.name for p in PROVIDERS]
    if current_name not in names:
        return names[0]
    idx = names.index(current_name)
    if idx + 1 < len(names):
        return names[idx + 1]
    return names[-1]


def provider_by_name(name: str) -> Provider:
    for p in PROVIDERS:
        if p.name == name:
            return p
    return PROVIDERS[0]


def preferred_order_for_stage(stage: str) -> list[str]:
    """Унифицированная цепочка: LMStudio -> GigaChat -> OpenRouter.

    * Для quality-critical стадий поднимаем OpenRouter раньше GigaChat,
    *   потому что GigaChat хуже держит длинные русские контексты.
    """
    if stage == EMBEDDING_STAGE:
        return ["custom:lmstudio", "GigaChat", "OpenRouter"]
    if stage in QUALITY_CRITICAL_STAGES:
        return ["custom:lmstudio", "OpenRouter", "GigaChat"]
    return [p.name for p in PROVIDERS]


def _circuit_open(state: dict) -> bool:
    open_until = parse_ts(state.get("circuit_open_until"))
    return bool(open_until and now_utc() < open_until)


def _open_circuit(state: dict, reason: str) -> None:
    until = now_utc() + timedelta(minutes=CIRCUIT_OPEN_MIN)
    state["circuit_open_until"] = iso(until)
    state["circuit_open_reason"] = reason


def _close_circuit(state: dict) -> None:
    if state.get("circuit_open_until"):
        state.pop("circuit_open_until", None)
        state.pop("circuit_open_reason", None)


def first_healthy_provider(order: list[str]) -> str:
    for name in order:
        if check_provider_health(provider_by_name(name)):
            return name
    return order[0]


def main() -> None:
    state = load_state()
    stage_name = (os.getenv("HERMES_DIGEST_STAGE", "default") or "default").strip()
    stage_order = preferred_order_for_stage(stage_name)
    state["stage_provider_order"] = stage_order
    active_name = state.get("active_provider", "custom:lmstudio")
    active_provider = provider_by_name(active_name)
    primary = PROVIDERS[0]

    active_ok = check_provider_health(active_provider)
    append_history(state, active_name, active_ok)

    if active_name == primary.name and active_ok:
        _close_circuit(state)
        if stage_name in QUALITY_CRITICAL_STAGES:
            best_now = first_healthy_provider(stage_order)
            state["active_provider"] = best_now
            state["status"] = "stage_routed"
            save_state(state)
            print(json.dumps(state, ensure_ascii=False, indent=2))
            return
        state["last_local_healthy_at"] = iso(now_utc())
        state["status"] = "primary_healthy"
        save_state(state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return

    if active_name == primary.name and not active_ok:
        fail_count = failures_in_window(state, primary.name, ERROR_BURST_WINDOW_MIN)
        last_local_ok = parse_ts(state.get("last_local_healthy_at"))
        unhealthy_too_long = False
        if last_local_ok:
            unhealthy_too_long = now_utc() - last_local_ok > timedelta(minutes=UNAVAILABLE_TIMEOUT_MIN)
        else:
            unhealthy_too_long = True

        if fail_count >= ERRORS_TO_SWITCH or unhealthy_too_long:
            next_name = pick_fallback(primary.name)
            state["active_provider"] = next_name
            state["last_switch_at"] = iso(now_utc())
            reason = "error_burst" if fail_count >= ERRORS_TO_SWITCH else "local_unavailable_timeout"
            state["switch_reason"] = reason
            state["status"] = "switched_to_fallback"
            _open_circuit(state, reason)
        else:
            state["status"] = "waiting_before_failover"

        save_state(state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return

    # ! Если активен fallback и circuit ещё открыт — primary не пробуем.
    if _circuit_open(state):
        state["status"] = "circuit_open_keep_fallback"
        save_state(state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return
    # Если активен fallback, проверяем локальный и возвращаемся при восстановлении
    local_ok = check_provider_health(primary)
    append_history(state, primary.name, local_ok)
    if local_ok:
        _close_circuit(state)
        state["active_provider"] = primary.name
        state["last_local_healthy_at"] = iso(now_utc())
        state["last_switch_at"] = iso(now_utc())
        state["switch_reason"] = "auto_return_to_primary"
        state["status"] = "returned_to_primary"
    else:
        # fallback тоже может падать, идем дальше по цепочке
        if not active_ok:
            next_name = pick_fallback(active_name)
            state["active_provider"] = next_name
            state["last_switch_at"] = iso(now_utc())
            state["switch_reason"] = "fallback_unhealthy"
            state["status"] = "switched_to_next_fallback"
        else:
            state["status"] = "fallback_active"

    save_state(state)
    print(json.dumps(state, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
