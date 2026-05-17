#!/usr/bin/env python3
"""
VPN Guard Agent для пайплайна дайджеста.

Политика по умолчанию (HERMES_VPN_MANUAL_ONLY=1):
- Оператор всегда поднимает Amnezia VPN вручную через GUI.
- Hermes НЕ запускает self-managed xray/awg и НЕ вызывает vpn_controller ensure.
- Если GUI уже слушает 127.0.0.1:10808 — только регистрируем external_amnezia_gui
  (vpn_proxy.json) для телеметрии collect/web_render.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


VPN_CONTROLLER = Path("/home/maksim/.hermes/digest/scripts/vpn_controller.py")
STATE_FILE = Path("/home/maksim/.hermes/digest/runtime/vpn_guard_state.json")
DEFAULT_PROFILE = "germaniya_156_118"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def vpn_manual_only() -> bool:
    raw = os.environ.get("HERMES_VPN_MANUAL_ONLY", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _run_controller(action: str, *, extra_args: list[str] | None = None, timeout_sec: int = 45) -> dict:
    if not VPN_CONTROLLER.exists():
        return {"ok": False, "error": f"vpn_controller_not_found:{VPN_CONTROLLER}"}
    cmd = ["python3", str(VPN_CONTROLLER), action]
    if extra_args:
        cmd.extend(extra_args)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0 and action not in {"connect"}:
            return {
                "ok": False,
                "error": "controller_non_zero_exit",
                "returncode": proc.returncode,
                "stderr_preview": (proc.stderr or "")[:1200],
            }
        payload = json.loads(proc.stdout or "{}")
        return {"ok": True, "payload": payload, "returncode": proc.returncode}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _telegram_reachable(probe: dict) -> bool:
    for p in probe.get("probes") or []:
        if p.get("url") == "https://t.me":
            return bool(p.get("reachable"))
    return False


def _pipeline_ready(status_payload: dict) -> bool:
    """Готовность к geo-источникам: VPN зарегистрирован или ключевые URL доступны."""
    proxy = status_payload.get("active_proxy") or {}
    if proxy.get("backend") in {"external_amnezia_gui", "xray", "awg"}:
        return True
    probe = status_payload.get("resource_probe") or {}
    if probe.get("all_reachable"):
        return True
    if _telegram_reachable(probe) and status_payload.get("external_socks_listening"):
        return True
    return False


def ensure_for_pipeline() -> dict:
    status_res = _run_controller("status")
    if not status_res.get("ok"):
        out = {
            "checked_at": _now(),
            "status": "error",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "vpn_manual_only": vpn_manual_only(),
            "reason": "status_unavailable",
            "controller_status_error": status_res,
        }
        save_state(out)
        return out

    status_payload = status_res["payload"]
    manual = vpn_manual_only() or status_payload.get("vpn_manual_only", True)

    if _pipeline_ready(status_payload):
        out = {
            "checked_at": _now(),
            "status": "ready",
            "ready_for_blocked_resources": True,
            "manual_action_required": False,
            "vpn_manual_only": manual,
            "mode": "manual" if manual else status_payload.get("mode", "cli"),
            "status_snapshot": status_payload,
            "note": (
                "VPN вручную (Amnezia GUI) зарегистрирован или ресурсы доступны."
                if manual
                else "Ключевые ресурсы доступны, VPN-переключение не требуется."
            ),
        }
        save_state(out)
        return out

    if manual:
        if status_payload.get("external_socks_listening"):
            reg = _run_controller(
                "connect",
                extra_args=[
                    "--profile",
                    os.environ.get("HERMES_VPN_PROFILE", DEFAULT_PROFILE),
                    "--prefer",
                    "external",
                ],
                timeout_sec=60,
            )
            after_res = _run_controller("status")
            after_payload = after_res.get("payload") if after_res.get("ok") else status_payload
            ready = _pipeline_ready(after_payload)
            out = {
                "checked_at": _now(),
                "status": "ready" if ready else "degraded",
                "ready_for_blocked_resources": ready,
                "manual_action_required": not ready,
                "vpn_manual_only": True,
                "mode": "manual",
                "status_snapshot": after_payload,
                "register_external": reg.get("payload"),
                "note": (
                    "Зарегистрирован внешний Amnezia GUI (без автоподъёма xray/awg)."
                    if ready
                    else "Amnezia GUI активен, но часть probe-URL недоступна (допустимо для Reuters/antibot)."
                ),
            }
            save_state(out)
            return out

        out = {
            "checked_at": _now(),
            "status": "manual_action_required",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "vpn_manual_only": True,
            "mode": "manual",
            "status_snapshot": status_payload,
            "operator_instruction": (
                "Включите VPN в приложении Amnezia (GUI), дождитесь подключения, "
                "затем повторите сбор. Hermes не поднимает VPN автоматически."
            ),
            "note": "HERMES_VPN_MANUAL_ONLY=1: ожидается ручной Amnezia GUI на 127.0.0.1:10808.",
        }
        save_state(out)
        return out

    # * Legacy CLI-режим (HERMES_VPN_MANUAL_ONLY=0): автоподключение через ensure.
    ensure_res = _run_controller("ensure", timeout_sec=90)
    if not ensure_res.get("ok"):
        out = {
            "checked_at": _now(),
            "status": "error",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "vpn_manual_only": False,
            "mode": "cli",
            "reason": "ensure_failed",
            "status_snapshot": status_payload,
            "ensure_error": ensure_res,
        }
        save_state(out)
        return out

    after_res = _run_controller("status")
    after_payload = after_res.get("payload") if after_res.get("ok") else status_payload
    ready = _pipeline_ready(after_payload)
    out = {
        "checked_at": _now(),
        "status": "ready" if ready else "degraded",
        "ready_for_blocked_resources": ready,
        "manual_action_required": not ready,
        "vpn_manual_only": False,
        "mode": "cli",
        "status_snapshot": after_payload,
        "ensure_result": ensure_res.get("payload"),
        "note": "Автоподключение VPN (legacy cli-режим).",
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
