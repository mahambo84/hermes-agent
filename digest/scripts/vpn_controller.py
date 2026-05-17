#!/usr/bin/env python3
"""
vpn_controller.py — Amnezia VPN controller (L3).

* Управляет тремя бэкендами:
    - ExternalAmneziaBackend — pass-through; распознаёт уже работающий
      AmneziaVPN GUI-клиент (он держит SOCKS5 на 127.0.0.1:10808). В этом
      режиме мы не запускаем свой xray, а просто адресуемся к чужому.
    - XRayBackend  — основной, запускает xray-core как фоновый процесс,
      экспонирует SOCKS5 на 127.0.0.1:10808 и HTTP на 127.0.0.1:10809.
    - AwgBackend   — резервный, AmneziaWG 2.0 через `sudo -n awg-quick`.
* connect_profile(slug, prefer="auto") сначала пытается использовать
  external GUI (если он активен), затем поднимает свой XRay, и только
  при их фейле — AmneziaWG.
* Состояние пишет в:
    - runtime/vpn_state.json    — общая телеметрия,
    - runtime/vpn_proxy.json    — параметры прокси для web_render и collect.
* CLI: status / ensure / connect / disconnect / switch / list-profiles.

WireGuard (классический wg-quick) больше не поддерживается.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
RUNTIME_DIR = DIGEST_ROOT / "runtime"
STATE_FILE = RUNTIME_DIR / "vpn_state.json"
PROXY_FILE = RUNTIME_DIR / "vpn_proxy.json"
PROFILES_ROOT = DIGEST_ROOT / "vpn_profiles"
INDEX_PATH = PROFILES_ROOT / "index.json"

XRAY_BIN = os.environ.get("HERMES_XRAY_BIN", "/usr/local/bin/xray")
AWG_QUICK_BIN = os.environ.get("HERMES_AWG_QUICK_BIN", "awg-quick")

XRAY_SOCKS = "socks5://127.0.0.1:10808"
XRAY_HTTP = "http://127.0.0.1:10809"

# * Без antibot-сайтов (Reuters/BBC дают 401/403 на curl — не индикатор VPN).
DEFAULT_PROBES = [
    "https://t.me",
    "https://www.newsnow.co.uk",
]

# * HTTP-статусы antibot-доменов: для probe считаем «доступен» (VPN/сеть ок, wall на curl).
PROBE_ANTIBOT_HTTP_OK = {401, 403}
PROBE_ANTIBOT_HOST_SUFFIXES = (
    "reuters.com",
    "bbc.com",
    "bbci.co.uk",
)


@dataclass
class VpnConfig:
    probe_urls: list[str] = field(default_factory=lambda: list(DEFAULT_PROBES))
    probe_timeout_sec: int = 5
    connect_timeout_sec: int = 30
    connect_retries: int = 2
    retry_delay_sec: int = 3
    xray_settle_seconds: float = 2.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def vpn_manual_only() -> bool:
    """Оператор поднимает Amnezia VPN вручную; Hermes не стартует xray/awg сам."""
    raw = os.environ.get("HERMES_VPN_MANUAL_ONLY", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _read_int_env(name: str, default: int, *, lo: int, hi: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except ValueError:
        return default
    return max(lo, min(hi, v))


def load_config() -> VpnConfig:
    probe_raw = os.environ.get("HERMES_VPN_PROBE_URLS", "").strip()
    return VpnConfig(
        probe_urls=[u.strip() for u in probe_raw.split(",") if u.strip()] or DEFAULT_PROBES,
        probe_timeout_sec=_read_int_env("HERMES_VPN_PROBE_TIMEOUT_SEC", 5, lo=1, hi=60),
        connect_timeout_sec=_read_int_env("HERMES_VPN_CONNECT_TIMEOUT_SEC", 30, lo=5, hi=180),
        connect_retries=_read_int_env("HERMES_VPN_CONNECT_RETRIES", 2, lo=1, hi=5),
        retry_delay_sec=_read_int_env("HERMES_VPN_RETRY_DELAY_SEC", 3, lo=1, hi=60),
    )


def _run_command(command: str, timeout: int = 25) -> dict:
    if not command:
        return {"ok": False, "error": "command_is_empty"}
    try:
        proc = subprocess.run(
            shlex.split(command),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:2000],
            "stderr": (proc.stderr or "").strip()[:1000],
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _probe_antibot_host(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return any(host == sfx or host.endswith(f".{sfx}") for sfx in PROBE_ANTIBOT_HOST_SUFFIXES)


def probe_url(url: str, timeout_sec: int = 5, *, proxy_http: str | None = None) -> dict:
    """Проверка доступности URL. Если задан proxy_http — через него."""
    via_proxy = bool(proxy_http)
    try:
        if proxy_http:
            handler = urllib.request.ProxyHandler({"http": proxy_http, "https": proxy_http})
            opener = urllib.request.build_opener(handler)
            req = urllib.request.Request(url, method="GET")
            with opener.open(req, timeout=timeout_sec) as resp:
                status = int(resp.status)
                antibot_ok = _probe_antibot_host(url) and status in PROBE_ANTIBOT_HTTP_OK
                return {
                    "url": url,
                    "reachable": True,
                    "status": status,
                    "via_proxy": True,
                    "antibot_wall": antibot_ok,
                }
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
            status = int(resp.status)
            antibot_ok = _probe_antibot_host(url) and status in PROBE_ANTIBOT_HTTP_OK
            return {
                "url": url,
                "reachable": True,
                "status": status,
                "via_proxy": False,
                "antibot_wall": antibot_ok,
            }
    except urllib.error.HTTPError as exc:
        status = int(getattr(exc, "code", 0) or 0)
        if _probe_antibot_host(url) and status in PROBE_ANTIBOT_HTTP_OK:
            return {
                "url": url,
                "reachable": True,
                "status": status,
                "via_proxy": via_proxy,
                "antibot_wall": True,
                "note": "antibot_http_ok_for_vpn_probe",
            }
        return {"url": url, "reachable": False, "status": status, "error": str(exc)[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "reachable": False, "error": str(exc)[:200]}


def probe_resources(cfg: VpnConfig, *, proxy_http: str | None = None) -> dict:
    probes = [probe_url(u, cfg.probe_timeout_sec, proxy_http=proxy_http) for u in cfg.probe_urls]
    blocked = [p for p in probes if not p.get("reachable")]
    return {
        "probes": probes,
        "blocked_count": len(blocked),
        "all_reachable": len(blocked) == 0,
        "degraded_mode": len(blocked) > 0,
    }


def _save_state(state: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _save_proxy(payload: dict | None) -> None:
    """payload=None — стереть файл (нет активного прокси-туннеля)."""
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    if payload is None:
        if PROXY_FILE.exists():
            PROXY_FILE.unlink()
        return
    PROXY_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_index() -> dict:
    if not INDEX_PATH.exists():
        return {"profiles": {}, "generated_at": None}
    try:
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"profiles": {}, "generated_at": None}


def list_profiles() -> dict:
    idx = load_index()
    profiles = idx.get("profiles", {})
    return {
        "profiles_dir": str(PROFILES_ROOT),
        "index_generated_at": idx.get("generated_at"),
        "count": len(profiles),
        "profiles": profiles,
    }


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


def _socks_port_listening(host: str = "127.0.0.1", port: int = 10808) -> bool:
    """Быстрая TCP-проверка LISTEN на порту (без сторонних библиотек)."""
    import socket
    try:
        with socket.create_connection((host, port), timeout=0.8):
            return True
    except OSError:
        return False


def _probe_via_socks5(socks5_url: str, *, timeout: int = 6) -> dict:
    """Probe ipinfo.io через SOCKS5-прокси, чтобы понять, выходим ли мы наружу.

    * Возвращает {ok, status, ip, country, raw_error}.
    * Для SOCKS5 нужен пакет `socks` (PySocks). Если отсутствует — fallback
      на curl, который установлен на машине.
    """
    cmd = (
        f"curl -s --max-time {timeout} --socks5-hostname "
        f"{socks5_url.replace('socks5://', '')} https://ipinfo.io/json"
    )
    run = _run_command(cmd, timeout=timeout + 2)
    if not run.get("ok"):
        return {"ok": False, "error": run.get("stderr") or run.get("error") or "curl_failed"}
    try:
        payload = json.loads(run.get("stdout") or "{}")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"invalid_json:{exc}"}
    return {
        "ok": True,
        "ip": payload.get("ip"),
        "country": payload.get("country"),
        "city": payload.get("city"),
        "org": payload.get("org"),
    }


class ExternalAmneziaBackend:
    """Pass-through к уже запущенному AmneziaVPN GUI.

    * GUI поднимает свой собственный XRay и держит SOCKS5 на 127.0.0.1:10808
      (стандартный inbound у Amnezia). Если он активен — Hermes просто
      использует его как готовый прокси, не плодя второй xray-процесс
      и не конфликтуя на портах.
    * `connect()` ничего не запускает; проверяет доступность сокета +
      делает probe через ipinfo, чтобы убедиться что трафик реально идёт
      через VPN.
    * `disconnect()` — no-op: GUI не наш, мы его не глушим.
    """

    name = "external_amnezia_gui"

    def __init__(self, cfg: VpnConfig) -> None:
        self.cfg = cfg

    def connect(self, slug: str) -> dict:
        if not _socks_port_listening("127.0.0.1", 10808):
            return {"ok": False, "error": "amnezia_gui_socks_not_listening:127.0.0.1:10808"}
        probe = _probe_via_socks5(XRAY_SOCKS, timeout=self.cfg.probe_timeout_sec)
        if not probe.get("ok"):
            return {
                "ok": False,
                "error": "amnezia_gui_probe_failed",
                "details": probe.get("error"),
            }
        return {
            "ok": True,
            "kind": self.name,
            "slug": slug,
            "socks5": XRAY_SOCKS,
            "http": None,  # ! AmneziaVPN GUI экспонирует только SOCKS5.
            "exit_ip": probe.get("ip"),
            "exit_country": probe.get("country"),
            "exit_city": probe.get("city"),
            "exit_org": probe.get("org"),
        }

    def disconnect(self, slug: str | None = None) -> dict:
        # ! Мы не управляем GUI, отключение делается только пользователем
        return {"ok": True, "note": "external_amnezia_gui_left_running"}


class XRayBackend:
    """Xray-core process manager. Экспонирует SOCKS5/HTTP на localhost."""

    name = "xray"

    def __init__(self, cfg: VpnConfig) -> None:
        self.cfg = cfg

    def _pid_file(self, slug: str) -> Path:
        return RUNTIME_DIR / f"xray_{slug}.pid"

    def _log_file(self, slug: str) -> Path:
        return RUNTIME_DIR / f"xray_{slug}.log"

    def _profile_path(self, slug: str) -> Path | None:
        idx = load_index().get("profiles", {})
        path = idx.get(slug, {}).get("xray_path")
        if path and Path(path).exists():
            return Path(path)
        return None

    def is_running(self, slug: str) -> bool:
        pid_file = self._pid_file(slug)
        if not pid_file.exists():
            return False
        try:
            pid = int(pid_file.read_text().strip())
        except Exception:  # noqa: BLE001
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def stop_all(self) -> dict:
        stopped = []
        for pid_file in RUNTIME_DIR.glob("xray_*.pid"):
            try:
                pid = int(pid_file.read_text().strip())
                os.kill(pid, signal.SIGTERM)
                stopped.append(pid)
            except Exception:  # noqa: BLE001
                pass
            try:
                pid_file.unlink()
            except OSError:
                pass
        return {"ok": True, "stopped_pids": stopped}

    def connect(self, slug: str) -> dict:
        config = self._profile_path(slug)
        if not config:
            return {"ok": False, "error": f"xray_profile_not_found:{slug}"}
        if not Path(XRAY_BIN).exists():
            return {"ok": False, "error": f"xray_binary_not_installed:{XRAY_BIN}"}
        # ! Сначала глушим любые предыдущие xray-процессы — порт уже занят.
        self.stop_all()
        log = self._log_file(slug)
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            log_handle = log.open("ab")
            proc = subprocess.Popen(  # noqa: S603
                [XRAY_BIN, "run", "-config", str(config)],
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"spawn_failed:{exc}"}
        self._pid_file(slug).write_text(str(proc.pid), encoding="utf-8")
        time.sleep(self.cfg.xray_settle_seconds)
        if proc.poll() is not None:
            return {
                "ok": False,
                "error": f"xray_exited_immediately:rc={proc.returncode}",
                "log_tail": _tail_log(log, lines=20),
            }
        return {
            "ok": True,
            "pid": proc.pid,
            "config": str(config),
            "socks5": XRAY_SOCKS,
            "http": XRAY_HTTP,
            "log_file": str(log),
        }

    def disconnect(self, slug: str | None = None) -> dict:
        if slug is None:
            return self.stop_all()
        pid_file = self._pid_file(slug)
        if not pid_file.exists():
            return {"ok": True, "note": "no_active_xray"}
        try:
            pid = int(pid_file.read_text().strip())
            os.kill(pid, signal.SIGTERM)
            time.sleep(0.5)
            try:
                os.kill(pid, 0)
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            pid_file.unlink()
            return {"ok": True, "stopped_pid": pid}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}


class AwgBackend:
    """AmneziaWG 2.0 через awg-quick (sudo -n)."""

    name = "awg"

    def __init__(self, cfg: VpnConfig) -> None:
        self.cfg = cfg

    def _profile_path(self, slug: str) -> Path | None:
        idx = load_index().get("profiles", {})
        path = idx.get(slug, {}).get("awg_path")
        if path and Path(path).exists():
            return Path(path)
        return None

    def connect(self, slug: str) -> dict:
        config = self._profile_path(slug)
        if not config:
            return {"ok": False, "error": f"awg_profile_not_found:{slug}"}
        cmd = f"sudo -n {AWG_QUICK_BIN} up {config}"
        return _run_command(cmd, timeout=self.cfg.connect_timeout_sec)

    def disconnect(self, slug: str | None = None) -> dict:
        if slug is None:
            run = _run_command(f"sudo -n {AWG_QUICK_BIN} show interfaces", timeout=10)
            interfaces = (run.get("stdout") or "").split()
            results = [
                _run_command(f"sudo -n {AWG_QUICK_BIN} down {iface}", timeout=15)
                for iface in interfaces
            ]
            return {"ok": all(r.get("ok") for r in results), "results": results}
        config = self._profile_path(slug)
        if not config:
            return {"ok": True, "note": f"awg_profile_not_found:{slug}"}
        return _run_command(f"sudo -n {AWG_QUICK_BIN} down {config}", timeout=self.cfg.connect_timeout_sec)


def _tail_log(path: Path, lines: int = 20) -> str:
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""
    return "\n".join(text.splitlines()[-lines:])


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def status_snapshot(cfg: VpnConfig) -> dict:
    proxy = read_active_proxy()
    proxy_http = proxy.get("http") if proxy and proxy.get("backend") == "xray" else None
    probe = probe_resources(cfg, proxy_http=proxy_http)
    idx = load_index()
    manual = vpn_manual_only()
    return {
        "checked_at": _now(),
        "mode": "manual" if manual else "cli",
        "vpn_manual_only": manual,
        "external_socks_listening": _socks_port_listening("127.0.0.1", 10808),
        "active_proxy": proxy,
        "resource_probe": probe,
        "available_profiles": list((idx.get("profiles") or {}).keys()),
    }


def read_active_proxy() -> dict | None:
    if not PROXY_FILE.exists():
        return None
    try:
        return json.loads(PROXY_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _try_connect(backend, slug: str, cfg: VpnConfig) -> dict:
    last_run: dict = {}
    for attempt in range(cfg.connect_retries):
        last_run = backend.connect(slug)
        if last_run.get("ok"):
            break
        time.sleep(cfg.retry_delay_sec)
    return last_run


def _post_connect_probe(cfg: VpnConfig, backend_name: str) -> dict:
    """После connect делаем resource_probe.

    * Для self-managed XRay — через локальный HTTP-прокси на 127.0.0.1:10809.
    * Для AWG — напрямую (трафик идёт через TUN-интерфейс).
    * Для external_amnezia_gui — напрямую: GUI работает в режиме
      full-tunnel TUN, поэтому весь системный трафик уже пришёл из VPN,
      явный прокси не нужен.
    """
    proxy_http = XRAY_HTTP if backend_name == "xray" else None
    return probe_resources(cfg, proxy_http=proxy_http)


def connect_profile(cfg: VpnConfig, slug: str, *, prefer: str = "auto") -> dict:
    idx = load_index().get("profiles", {})
    profile = idx.get(slug)
    if not profile:
        return {
            "ok": False,
            "error": f"profile_not_found:{slug}",
            "available": sorted(idx.keys()),
        }

    # * Авто-режим: external GUI > self-managed XRay > AWG fallback.
    order: list[str]
    if prefer == "auto":
        primary = profile.get("primary") or "xray"
        fallback = profile.get("fallback")
        order = ["external_amnezia_gui", primary]
        if fallback and fallback not in order:
            order.append(fallback)
    elif prefer == "external":
        order = ["external_amnezia_gui"]
    elif prefer in {"xray", "awg"}:
        order = [prefer]
    else:
        return {"ok": False, "error": f"invalid_prefer:{prefer}"}

    attempts: list[dict] = []
    backend_used: str | None = None
    final_probe: dict = {}
    backend_meta: dict = {}
    for backend_name in order:
        if backend_name == "xray" and not profile.get("xray_path"):
            attempts.append({"backend": "xray", "ok": False, "skipped": "no_xray_path"})
            continue
        if backend_name == "awg" and not profile.get("awg_path"):
            attempts.append({"backend": "awg", "ok": False, "skipped": "no_awg_path"})
            continue
        if backend_name == "external_amnezia_gui":
            backend = ExternalAmneziaBackend(cfg)
        elif backend_name == "xray":
            backend = XRayBackend(cfg)
        else:
            backend = AwgBackend(cfg)
        run = _try_connect(backend, slug, cfg)
        attempts.append({"backend": backend_name, "ok": run.get("ok"), "result": run})
        if not run.get("ok"):
            continue
        probe = _post_connect_probe(cfg, backend_name)
        attempts[-1]["probe"] = probe
        if probe.get("all_reachable") or probe.get("blocked_count", 0) <= 1:
            # ! Допускаем 1 заблокированный URL (например Reuters даёт 401
            # из-за antibot, что не относится к VPN).
            backend_used = backend_name
            final_probe = probe
            backend_meta = run
            if backend_name == "external_amnezia_gui":
                _save_proxy(
                    {
                        "backend": "external_amnezia_gui",
                        "slug": slug,
                        "socks5": XRAY_SOCKS,
                        "http": None,
                        "exit_ip": run.get("exit_ip"),
                        "exit_country": run.get("exit_country"),
                        "since": _now(),
                    }
                )
            elif backend_name == "xray":
                _save_proxy(
                    {
                        "backend": "xray",
                        "slug": slug,
                        "socks5": XRAY_SOCKS,
                        "http": XRAY_HTTP,
                        "since": _now(),
                    }
                )
            else:
                _save_proxy(
                    {
                        "backend": "awg",
                        "slug": slug,
                        "tun": f"awg-{slug}",
                        "since": _now(),
                    }
                )
            break
        if backend_name == "xray":
            backend.disconnect(slug)

    state = {
        "action": "connect",
        "slug": slug,
        "prefer": prefer,
        "tried": [a["backend"] for a in attempts],
        "attempts": attempts,
        "connected": bool(backend_used),
        "backend_used": backend_used,
        "final_probe": final_probe,
        "ts": _now(),
    }
    if not backend_used:
        _save_proxy(None)
    _save_state(state)
    return state


def disconnect(cfg: VpnConfig) -> dict:
    """Глушит и xray, и awg вне зависимости от текущего состояния."""
    xray_res = XRayBackend(cfg).disconnect(None)
    awg_res = AwgBackend(cfg).disconnect(None)
    _save_proxy(None)
    out = {
        "action": "disconnect",
        "xray": xray_res,
        "awg": awg_res,
        "ts": _now(),
    }
    _save_state(out)
    return out


def switch_profile(cfg: VpnConfig, slug: str, *, prefer: str = "auto") -> dict:
    down = disconnect(cfg)
    up = connect_profile(cfg, slug, prefer=prefer)
    out = {
        "action": "switch",
        "slug": slug,
        "down": down,
        "up": up,
        "ts": _now(),
    }
    _save_state(out)
    return out


def register_external_gui(cfg: VpnConfig, slug: str | None = None) -> dict:
    """Регистрирует уже запущенный Amnezia GUI (SOCKS :10808), без подъёма xray/awg."""
    idx = load_index().get("profiles", {})
    if not idx:
        return {"ok": False, "error": "no_profiles", "available": []}
    use_slug = slug or next(iter(idx))
    if use_slug not in idx:
        return {"ok": False, "error": f"profile_not_found:{use_slug}", "available": sorted(idx.keys())}
    return connect_profile(cfg, use_slug, prefer="external")


def ensure_connected(cfg: VpnConfig) -> dict:
    """Проверяем доступность; при manual-only — только регистрация GUI, без автоподъёма VPN."""
    snap = status_snapshot(cfg)
    if snap["resource_probe"]["all_reachable"]:
        return {"action": "noop", "reason": "resources_reachable", "snapshot": snap}
    idx = load_index().get("profiles", {})
    if not idx:
        return {"action": "noop", "reason": "no_profiles", "snapshot": snap}
    slug = next(iter(idx))
    if vpn_manual_only():
        if snap.get("external_socks_listening"):
            reg = register_external_gui(cfg, slug)
            return {
                "action": "register_external",
                "reason": "vpn_manual_only",
                "snapshot": snap,
                "register": reg,
            }
        return {
            "action": "manual_required",
            "reason": "vpn_manual_only_no_gui_socks",
            "snapshot": snap,
            "operator_instruction": "Включите Amnezia VPN в GUI (SOCKS 127.0.0.1:10808), затем повторите.",
        }
    return connect_profile(cfg, slug, prefer="auto")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes Amnezia VPN controller")
    parser.add_argument(
        "action",
        choices=["status", "ensure", "connect", "disconnect", "switch", "list-profiles"],
    )
    parser.add_argument("--profile", default=None)
    parser.add_argument(
        "--prefer",
        default="auto",
        choices=["auto", "external", "xray", "awg"],
        help=(
            "auto: сначала external GUI, потом self-managed XRay, потом AWG. "
            "external: только AmneziaVPN GUI. "
            "xray: только self-managed xray-core. "
            "awg: только AmneziaWG 2.0."
        ),
    )
    args = parser.parse_args()

    cfg = load_config()
    if args.action == "status":
        _print(status_snapshot(cfg))
        return 0
    if args.action == "ensure":
        _print(ensure_connected(cfg))
        return 0
    if args.action == "list-profiles":
        _print(list_profiles())
        return 0
    if args.action == "connect":
        if not args.profile:
            _print({"ok": False, "error": "missing_--profile"})
            return 2
        result = connect_profile(cfg, args.profile, prefer=args.prefer)
        _print(result)
        return 0 if result.get("connected") else 1
    if args.action == "disconnect":
        _print(disconnect(cfg))
        return 0
    if args.action == "switch":
        if not args.profile:
            _print({"ok": False, "error": "missing_--profile"})
            return 2
        result = switch_profile(cfg, args.profile, prefer=args.prefer)
        _print(result)
        return 0 if result.get("up", {}).get("connected") else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
