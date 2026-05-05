#!/usr/bin/env python3
"""
honcho_observations.py — запись наблюдений конвейера в Honcho.

* Читает source_health_latest.json (хвост degradation_postmortem не публикуем).
* Формирует observations и conclusions про источники (роутинг, handle-fixes,
  VPN-требования, недоступность).
* Пишет в Honcho напрямую через honcho-ai SDK (вне зависимости от Hermes
  runtime — этот скрипт вызывается из cron-конвейера дайджеста, где
  плагин skipped).
* Используется как hook on_session_end для дайджест-сессий.

Usage:
    honcho_observations.py [--source-health PATH] [--dry-run]

Environment:
    HONCHO_BASE_URL   (default: http://localhost:8000)
    HONCHO_API_KEY    (optional; для локального стека не нужен)
    HONCHO_WORKSPACE  (default: hermes)
    HONCHO_AI_PEER    (default: hermes)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_HEALTH = Path("/home/maksim/.hermes/digest/runtime/source_health_latest.json")
OBSERVATION_LOG = Path("/home/maksim/.hermes/digest/runtime/honcho_observations.log")

DEFAULT_SESSION = "digest-source-observations"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_health(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[honcho_obs] cannot parse {path}: {exc}", file=sys.stderr)
        return {}


def summarize_health(health: dict) -> dict:
    """Группировка проблемных источников для observations."""
    items = health.get("items", []) or health.get("results", []) or []
    summary = {
        "ok": [],
        "needs_vpn": [],
        "needs_render": [],
        "handle_fix": [],
        "broken": [],
        "ts": health.get("generated_at") or health.get("ts") or now_iso(),
    }
    for it in items:
        sid = it.get("id") or it.get("source_id") or "<no_id>"
        rec = it.get("recommendation") or "ok"
        if rec in ("ok",):
            summary["ok"].append(sid)
        elif rec == "vpn_first":
            summary["needs_vpn"].append(sid)
        elif rec == "retry_with_render":
            summary["needs_render"].append(sid)
        elif rec == "handle_resolve":
            entry = {"id": sid}
            if it.get("suggested_handle"):
                entry["suggested_handle"] = it["suggested_handle"]
            summary["handle_fix"].append(entry)
        elif rec == "disable_or_replace":
            summary["broken"].append(sid)
    return summary


def build_observations(summary: dict) -> list[str]:
    """Декларативные observations — пишем в Honcho как messages/conclusions."""
    obs: list[str] = []
    obs.append(
        f"[{summary['ts']}] Источниковый health-check: ok={len(summary['ok'])}, "
        f"vpn_first={len(summary['needs_vpn'])}, render={len(summary['needs_render'])}, "
        f"handle_fix={len(summary['handle_fix'])}, broken={len(summary['broken'])}"
    )
    if summary["needs_vpn"]:
        obs.append(
            "Источники, требующие VPN-обход (geo-blocking): "
            + ", ".join(summary["needs_vpn"])
        )
    if summary["needs_render"]:
        obs.append(
            "Источники, требующие headless-рендера (anti-bot/JS-only): "
            + ", ".join(summary["needs_render"])
        )
    if summary["handle_fix"]:
        items_str = ", ".join(
            f"{e['id']}→{e.get('suggested_handle', '?')}" for e in summary["handle_fix"]
        )
        obs.append("Источники с расхождением handle (нужна правка sources.yaml): " + items_str)
    if summary["broken"]:
        obs.append(
            "Источники, рекомендованные к отключению/замене: "
            + ", ".join(summary["broken"])
        )
    return obs


def write_local_log(payload: dict) -> None:
    OBSERVATION_LOG.parent.mkdir(parents=True, exist_ok=True)
    with OBSERVATION_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def push_to_honcho(observations: list[str], degradations: list[str], dry_run: bool) -> dict:
    """Запись в Honcho через honcho-ai SDK.

    * Создаёт фиксированный workspace/peer/session и пишет messages.
    """
    if dry_run:
        return {"ok": True, "dry_run": True, "messages": len(observations) + len(degradations)}
    try:
        from honcho import Honcho
    except ImportError:
        return {"ok": False, "error": "honcho-ai SDK is not installed in this venv"}

    base_url = os.environ.get("HONCHO_BASE_URL", "http://localhost:8000")
    api_key = os.environ.get("HONCHO_API_KEY", "honcho_local_dev")
    workspace = os.environ.get("HONCHO_WORKSPACE", "hermes")
    ai_peer = os.environ.get("HONCHO_AI_PEER", "hermes")

    try:
        client = Honcho(base_url=base_url, api_key=api_key, workspace_id=workspace)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"honcho client init failed: {exc}"}

    session_name = DEFAULT_SESSION
    posted = 0
    try:
        peer = client.peer(ai_peer)
        session = client.session(session_name)
        for obs in observations:
            session.add_messages([peer.message(obs)])
            posted += 1
        for deg in degradations:
            session.add_messages([peer.message(f"DEGRADATION: {deg}")])
            posted += 1
        return {"ok": True, "session": session_name, "posted": posted}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"honcho push failed: {exc}", "posted": posted}


def main() -> int:
    parser = argparse.ArgumentParser(description="Push pipeline observations to Honcho")
    parser.add_argument("--source-health", default=str(DEFAULT_HEALTH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    health = load_health(Path(args.source_health))
    summary = summarize_health(health)
    observations = build_observations(summary)
    degradations: list[str] = []

    push_result = push_to_honcho(observations, degradations, dry_run=args.dry_run)
    payload = {
        "ts": now_iso(),
        "summary": summary,
        "observations": observations,
        "degradations": degradations,
        "push": push_result,
    }
    write_local_log(payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if push_result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
