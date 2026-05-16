#!/usr/bin/env python3
"""
VPN Guard Agent для пайплайна дайджеста.

Задача агента:
- Проверять доступность ресурсов (включая Telegram).
- Решать, можно ли продолжать работу без VPN.
- В режиме cli запускать автоподключение через vpn_controller.py ensure.
- В режиме manual формировать понятный сигнал оператору.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


VPN_CONTROLLER = Path("/home/maksim/.hermes/digest/scripts/vpn_controller.py")
STATE_FILE = Path("/home/maksim/.hermes/digest/runtime/vpn_guard_state.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_controller(action: str, timeout_sec: int = 45) -> dict:
    if not VPN_CONTROLLER.exists():
        return {"ok": False, "error": f"vpn_controller_not_found:{VPN_CONTROLLER}"}
    try:
        proc = subprocess.run(
            ["python3", str(VPN_CONTROLLER), action],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "ok": False,
                "error": "controller_non_zero_exit",
                "returncode": proc.returncode,
                "stderr_preview": (proc.stderr or "")[:1200],
            }
        payload = json.loads(proc.stdout or "{}")
        return {"ok": True, "payload": payload}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _evaluate_from_status(status_payload: dict) -> dict:
    mode = status_payload.get("mode", "manual")
    probe = status_payload.get("resource_probe", {})
    degraded = bool(probe.get("degraded_mode", True))
    blocked_count = int(probe.get("blocked_count", 0))
    return {
        "mode": mode,
        "degraded_mode": degraded,
        "blocked_count": blocked_count,
        "vpn_required": degraded,
        "telegram_blocked": any(
            p.get("url") == "https://t.me" and not p.get("reachable", False) for p in probe.get("probes", [])
        ),
    }


def ensure_for_pipeline() -> dict:
    status_res = _run_controller("status")
    if not status_res.get("ok"):
        out = {
            "checked_at": _now(),
            "status": "error",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "reason": "status_unavailable",
            "controller_status_error": status_res,
        }
        save_state(out)
        return out

    status_payload = status_res["payload"]
    eval_data = _evaluate_from_status(status_payload)
    if not eval_data["degraded_mode"]:
        out = {
            "checked_at": _now(),
            "status": "ready",
            "ready_for_blocked_resources": True,
            "manual_action_required": False,
            "mode": eval_data["mode"],
            "status_snapshot": status_payload,
            "note": "Ключевые ресурсы доступны, VPN-переключение не требуется.",
        }
        save_state(out)
        return out

    if eval_data["mode"] == "cli":
        ensure_res = _run_controller("ensure")
        if not ensure_res.get("ok"):
            out = {
                "checked_at": _now(),
                "status": "error",
                "ready_for_blocked_resources": False,
                "manual_action_required": True,
                "mode": "cli",
                "reason": "ensure_failed",
                "status_snapshot": status_payload,
                "ensure_error": ensure_res,
            }
            save_state(out)
            return out

        ensure_payload = ensure_res["payload"]
        after = ensure_payload.get("after", {})
        after_eval = _evaluate_from_status(after)
        out = {
            "checked_at": _now(),
            "status": "ready" if not after_eval["degraded_mode"] else "degraded",
            "ready_for_blocked_resources": not after_eval["degraded_mode"],
            "manual_action_required": bool(after_eval["degraded_mode"]),
            "mode": "cli",
            "status_snapshot": status_payload,
            "ensure_result": ensure_payload,
            "note": (
                "Автоподключение VPN выполнено успешно."
                if not after_eval["degraded_mode"]
                else "Автоподключение выполнено, но часть ресурсов все еще недоступна."
            ),
        }
        save_state(out)
        return out

    out = {
        "checked_at": _now(),
        "status": "manual_action_required",
        "ready_for_blocked_resources": False,
        "manual_action_required": True,
        "mode": eval_data["mode"],
        "status_snapshot": status_payload,
        "operator_instruction": (
            "Включите VPN в приложении Amnezia и повторите запуск сборщика."
        ),
        "note": (
            "CLI-автоматизация VPN недоступна. Это ожидаемо при использовании только GUI-конфига."
        ),
    }
    save_state(out)
    return out


def save_state(payload: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="VPN Guard Agent for digest pipeline")
    parser.add_argument("action", nargs="?", default="ensure_pipeline", choices=["ensure_pipeline"])
    args = parser.parse_args()
    if args.action == "ensure_pipeline":
        print(json.dumps(ensure_for_pipeline(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
