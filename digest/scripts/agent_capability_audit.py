#!/usr/bin/env python3
"""
agent_capability_audit.py — карта возможностей агента для холодного старта (J5).

* Прогон preconditions по каждой ключевой capability:
    - web_render service (127.0.0.1:8090)
    - FlareSolverr (127.0.0.1:8191)
    - Honcho API (127.0.0.1:8000)
    - LMStudio API (192.168.2.107:1234)
    - MTProto session
    - VPN-профили (наличие .conf)
    - Skills registry
* Результат: runtime/agent_capability_report.json
* Запускается:
    - cron-job 'agent-self-check' каждый час,
    - агентом при первом сообщении в свежей сессии (skill cold-start-check).

Usage:
    python3 agent_capability_audit.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPORT_PATH = Path("/home/maksim/.hermes/digest/runtime/agent_capability_report.json")
HERMES_HOME = Path("/home/maksim/.hermes")
TG_SESSION = HERMES_HOME / "digest/runtime/tg_sessions/digest_user.session"
VPN_PROFILES_DIR = HERMES_HOME / "digest/vpn_profiles"
SKILLS_REGISTRY = HERMES_HOME / "digest/skills/registry.yaml"


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_url(url: str, timeout: float = 3.0) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310
            return {"ok": True, "status": resp.status}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _check_tcp(host: str, port: int, timeout: float = 2.0) -> dict:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def check_web_render() -> dict:
    return {"name": "web_render", **_check_url("http://127.0.0.1:8090/healthz")}


def check_flaresolverr() -> dict:
    return {"name": "flaresolverr", **_check_url("http://127.0.0.1:8191/")}


def check_honcho() -> dict:
    return {"name": "honcho", **_check_url("http://127.0.0.1:8000/openapi.json")}


def check_lmstudio() -> dict:
    base = os.environ.get("LMSTUDIO_BASE_URL", "http://192.168.2.107:1234/v1")
    return {"name": "lmstudio", **_check_url(f"{base}/models")}


def check_embedding_proxy() -> dict:
    base = os.environ.get(
        "HERMES_EMBEDDING_PROXY_HEALTHZ", "http://127.0.0.1:8092/healthz"
    )
    return {"name": "embedding_proxy", **_check_url(base)}


def check_mtproto_session() -> dict:
    return {
        "name": "mtproto_session",
        "ok": TG_SESSION.exists(),
        "path": str(TG_SESSION),
        "size_bytes": TG_SESSION.stat().st_size if TG_SESSION.exists() else 0,
    }


def check_vpn_profiles() -> dict:
    """Amnezia-профили (XRay primary + AmneziaWG 2.0 backup) через index.json."""
    index_path = VPN_PROFILES_DIR / "index.json"
    if not index_path.exists():
        return {
            "name": "vpn_profiles",
            "ok": False,
            "count": 0,
            "profiles": [],
            "note": "index.json missing — run extract_amnezia_profiles.py",
        }
    try:
        import json as _json

        idx = _json.loads(index_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"name": "vpn_profiles", "ok": False, "error": str(exc)}
    profiles = idx.get("profiles", {}) or {}
    return {
        "name": "vpn_profiles",
        "ok": len(profiles) > 0,
        "count": len(profiles),
        "with_xray": [s for s, p in profiles.items() if p.get("xray_path")],
        "with_awg": [s for s, p in profiles.items() if p.get("awg_path")],
        "profiles": list(profiles.keys()),
    }


def check_vpn_runtime() -> dict:
    """Активное VPN-подключение (vpn_proxy.json), backend и exit IP."""
    proxy_file = HERMES_HOME / "digest/runtime/vpn_proxy.json"
    if not proxy_file.exists():
        return {
            "name": "vpn_runtime",
            "ok": False,
            "active": False,
            "note": "no vpn_proxy.json — VPN не поднят",
        }
    try:
        import json as _json

        payload = _json.loads(proxy_file.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"name": "vpn_runtime", "ok": False, "error": str(exc)}
    backend = payload.get("backend")
    return {
        "name": "vpn_runtime",
        "ok": backend in {"xray", "external_amnezia_gui", "awg"},
        "active": True,
        "backend": backend,
        "slug": payload.get("slug"),
        "socks5": payload.get("socks5"),
        "exit_ip": payload.get("exit_ip"),
        "exit_country": payload.get("exit_country"),
        "since": payload.get("since"),
    }


def check_skills_registry() -> dict:
    if not SKILLS_REGISTRY.exists():
        return {"name": "skills_registry", "ok": False, "error": "registry_missing"}
    try:
        import yaml

        data = yaml.safe_load(SKILLS_REGISTRY.read_text(encoding="utf-8"))
        skills = [s["id"] for s in data.get("skills", []) if s.get("id")]
        return {"name": "skills_registry", "ok": True, "skills": skills}
    except Exception as exc:  # noqa: BLE001
        return {"name": "skills_registry", "ok": False, "error": str(exc)}


def check_telegram_creds() -> dict:
    have_id = bool(os.environ.get("TELEGRAM_API_ID"))
    have_hash = bool(os.environ.get("TELEGRAM_API_HASH"))
    have_phone = bool(os.environ.get("TELEGRAM_PHONE"))
    if not (have_id and have_hash and have_phone):
        env_path = HERMES_HOME / ".env"
        if env_path.exists():
            text = env_path.read_text(encoding="utf-8")
            have_id = have_id or "TELEGRAM_API_ID=" in text
            have_hash = have_hash or "TELEGRAM_API_HASH=" in text
            have_phone = have_phone or "TELEGRAM_PHONE=" in text
    return {
        "name": "telegram_creds",
        "ok": have_id and have_hash and have_phone,
        "api_id": have_id,
        "api_hash": have_hash,
        "phone": have_phone,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes agent capability audit")
    parser.add_argument("--out", default=str(REPORT_PATH))
    args = parser.parse_args()

    capabilities = [
        check_web_render(),
        check_flaresolverr(),
        check_honcho(),
        check_lmstudio(),
        check_embedding_proxy(),
        check_mtproto_session(),
        check_telegram_creds(),
        check_vpn_profiles(),
        check_vpn_runtime(),
        check_skills_registry(),
    ]
    ok_count = sum(1 for c in capabilities if c.get("ok"))
    summary = {
        "ts": now_utc(),
        "ok_count": ok_count,
        "total": len(capabilities),
        "overall_ok": ok_count == len(capabilities),
        "capabilities": capabilities,
        "summary": {
            "ok_count": ok_count,
            "total": len(capabilities),
            "overall_ok": ok_count == len(capabilities),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok_count"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
