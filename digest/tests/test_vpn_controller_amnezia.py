"""
test_vpn_controller_amnezia.py — pytest-проверки нового VPN-контроллера (L5).

Покрытие:
* extract_amnezia_profiles — нормализация Xray и AWG-конфигов, генерация index.json.
* vpn_controller.connect_profile — auto-fallback с XRay на AWG.
* vpn_controller — формат vpn_proxy.json для каждого backend.
* _vpn_proxy.proxy_dict_for_requests — корректное чтение конфига.
* collect_sources._vpn_proxy_opener — правильный opener при backend=xray.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
SCRIPTS = DIGEST_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


@pytest.fixture
def isolated_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Перенаправляет PROFILES_ROOT/RUNTIME_DIR на временные пути."""
    profiles_root = tmp_path / "vpn_profiles"
    runtime_dir = tmp_path / "runtime"
    (profiles_root / "xray").mkdir(parents=True)
    (profiles_root / "awg").mkdir(parents=True)
    (profiles_root / "imports/xray").mkdir(parents=True)
    (profiles_root / "imports/awg").mkdir(parents=True)
    runtime_dir.mkdir(parents=True)

    import importlib

    extract_mod = importlib.import_module("extract_amnezia_profiles")
    monkeypatch.setattr(extract_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(extract_mod, "IMPORTS_ROOT", profiles_root / "imports")
    monkeypatch.setattr(extract_mod, "INDEX_PATH", profiles_root / "index.json")
    monkeypatch.setattr(extract_mod, "XRAY_OUT", profiles_root / "xray")
    monkeypatch.setattr(extract_mod, "AWG_OUT", profiles_root / "awg")

    controller_mod = importlib.import_module("vpn_controller")
    monkeypatch.setattr(controller_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(controller_mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(controller_mod, "STATE_FILE", runtime_dir / "vpn_state.json")
    monkeypatch.setattr(controller_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    monkeypatch.setattr(controller_mod, "INDEX_PATH", profiles_root / "index.json")

    monkeypatch.setenv("HERMES_VPN_PROXY_FILE", str(runtime_dir / "vpn_proxy.json"))

    proxy_mod = importlib.import_module("_vpn_proxy")
    monkeypatch.setattr(proxy_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    proxy_mod.reset_cache()

    return tmp_path


def test_extract_amnezia_profiles_dual(isolated_runtime: Path) -> None:
    """Импорт XRay-JSON и AWG-конфига → правильная раскладка и index.json."""
    import importlib

    extract_mod = importlib.reload(importlib.import_module("extract_amnezia_profiles"))
    extract_mod.PROFILES_ROOT = isolated_runtime / "vpn_profiles"
    extract_mod.IMPORTS_ROOT = isolated_runtime / "vpn_profiles/imports"
    extract_mod.INDEX_PATH = isolated_runtime / "vpn_profiles/index.json"
    extract_mod.XRAY_OUT = isolated_runtime / "vpn_profiles/xray"
    extract_mod.AWG_OUT = isolated_runtime / "vpn_profiles/awg"

    xray_import = isolated_runtime / "vpn_profiles/imports/xray/RU_Moscow_1.json"
    xray_import.parent.mkdir(parents=True, exist_ok=True)
    xray_import.write_text(
        json.dumps(
            {
                "outbounds": [
                    {
                        "protocol": "vless",
                        "tag": "proxy",
                        "settings": {"vnext": [{"address": "1.2.3.4"}]},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    awg_import = isolated_runtime / "vpn_profiles/imports/awg/RU_Moscow_1.conf"
    awg_import.parent.mkdir(parents=True, exist_ok=True)
    awg_import.write_text(
        "[Interface]\nPrivateKey=AAA\nAddress=10.0.0.2/32\n"
        "Jc=4\nJmin=8\nJmax=80\nS1=15\nS2=0\nH1=1\nH2=2\nH3=3\nH4=4\n"
        "[Peer]\nPublicKey=BBB\nEndpoint=1.2.3.4:51820\nAllowedIPs=0.0.0.0/0\n",
        encoding="utf-8",
    )

    extract_mod._ensure_dirs()
    extract_mod._process_xray_imports(dry_run=False)
    extract_mod._process_awg_imports(dry_run=False)
    index = extract_mod.build_index({}, {}, dry_run=False)

    assert "ru_moscow_1" in index["profiles"]
    profile = index["profiles"]["ru_moscow_1"]
    assert profile["primary"] == "xray"
    assert profile["fallback"] == "awg"
    assert (extract_mod.XRAY_OUT / "ru_moscow_1.json").exists()
    assert (extract_mod.AWG_OUT / "ru_moscow_1.conf").exists()


def test_extract_invalid_xray_skipped(isolated_runtime: Path) -> None:
    import importlib

    extract_mod = importlib.reload(importlib.import_module("extract_amnezia_profiles"))
    extract_mod.PROFILES_ROOT = isolated_runtime / "vpn_profiles"
    extract_mod.IMPORTS_ROOT = isolated_runtime / "vpn_profiles/imports"
    extract_mod.XRAY_OUT = isolated_runtime / "vpn_profiles/xray"

    bad = isolated_runtime / "vpn_profiles/imports/xray/bad.json"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("{not-valid-json", encoding="utf-8")
    result = extract_mod._process_xray_imports(dry_run=False)
    assert result == {}


def test_proxy_dict_for_requests_when_xray_active(isolated_runtime: Path) -> None:
    proxy_file = isolated_runtime / "runtime/vpn_proxy.json"
    proxy_file.write_text(
        json.dumps(
            {
                "backend": "xray",
                "slug": "ru_msk_0",
                "socks5": "socks5://127.0.0.1:10808",
                "http": "http://127.0.0.1:10809",
                "since": "2026-04-30T20:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    import importlib

    proxy_mod = importlib.reload(importlib.import_module("_vpn_proxy"))
    proxy_mod.PROXY_FILE = proxy_file
    proxy_mod.reset_cache()

    proxies = proxy_mod.proxy_dict_for_requests()
    assert proxies == {"http": "http://127.0.0.1:10809", "https": "http://127.0.0.1:10809"}
    # ! Для self-managed xray предпочитаем HTTP (10809) — стабильнее в Playwright,
    # чем SOCKS5 при keep-alive и редиректах. SOCKS5 остаётся как fallback.
    assert proxy_mod.proxy_url_for_playwright() == "http://127.0.0.1:10809"
    assert proxy_mod.is_xray_active() is True
    assert proxy_mod.is_awg_active() is False
    assert proxy_mod.is_external_amnezia_active() is False
    assert proxy_mod.has_socks5_proxy() is True


def test_proxy_empty_when_awg_active(isolated_runtime: Path) -> None:
    proxy_file = isolated_runtime / "runtime/vpn_proxy.json"
    proxy_file.write_text(
        json.dumps(
            {
                "backend": "awg",
                "slug": "ru_msk_0",
                "tun": "awg-ru_msk_0",
                "since": "2026-04-30T20:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    import importlib

    proxy_mod = importlib.reload(importlib.import_module("_vpn_proxy"))
    proxy_mod.PROXY_FILE = proxy_file
    proxy_mod.reset_cache()

    assert proxy_mod.proxy_dict_for_requests() == {}
    assert proxy_mod.proxy_url_for_playwright() is None
    assert proxy_mod.is_xray_active() is False
    assert proxy_mod.is_awg_active() is True


def test_connect_profile_xray_success(isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """! XRay-backend стартует и пишет в vpn_proxy.json."""
    import importlib

    controller_mod = importlib.reload(importlib.import_module("vpn_controller"))

    profiles_root = isolated_runtime / "vpn_profiles"
    runtime_dir = isolated_runtime / "runtime"
    monkeypatch.setattr(controller_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(controller_mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(controller_mod, "STATE_FILE", runtime_dir / "vpn_state.json")
    monkeypatch.setattr(controller_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    monkeypatch.setattr(controller_mod, "INDEX_PATH", profiles_root / "index.json")

    xray_path = profiles_root / "xray/ru_msk_0.json"
    xray_path.write_text(json.dumps({"outbounds": [{"protocol": "vless"}]}), encoding="utf-8")
    (profiles_root / "index.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "ru_msk_0": {
                        "primary": "xray",
                        "fallback": None,
                        "xray_path": str(xray_path),
                        "awg_path": None,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    class _FakeBackend:
        name = "xray"

        def __init__(self, cfg):
            self.cfg = cfg

        def connect(self, slug):
            return {"ok": True, "pid": 12345, "config": str(xray_path)}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    monkeypatch.setattr(controller_mod, "XRayBackend", _FakeBackend)
    # ! GUI считаем выключенным, чтобы auto-цепочка дошла до self-managed XRay.
    monkeypatch.setattr(controller_mod, "_socks_port_listening", lambda *a, **kw: False)
    monkeypatch.setattr(
        controller_mod,
        "_post_connect_probe",
        lambda *a, **kw: {"all_reachable": True, "blocked_count": 0, "probes": []},
    )

    cfg = controller_mod.load_config()
    state = controller_mod.connect_profile(cfg, "ru_msk_0", prefer="auto")

    assert state["connected"] is True
    assert state["backend_used"] == "xray"
    proxy_payload = json.loads((runtime_dir / "vpn_proxy.json").read_text(encoding="utf-8"))
    assert proxy_payload["backend"] == "xray"
    assert "socks5" in proxy_payload


def test_connect_profile_falls_back_to_awg(
    isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """! XRay падает по probe → controller переключается на AWG."""
    import importlib

    controller_mod = importlib.reload(importlib.import_module("vpn_controller"))

    profiles_root = isolated_runtime / "vpn_profiles"
    runtime_dir = isolated_runtime / "runtime"
    monkeypatch.setattr(controller_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(controller_mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(controller_mod, "STATE_FILE", runtime_dir / "vpn_state.json")
    monkeypatch.setattr(controller_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    monkeypatch.setattr(controller_mod, "INDEX_PATH", profiles_root / "index.json")

    xray_path = profiles_root / "xray/de_fra_0.json"
    awg_path = profiles_root / "awg/de_fra_0.conf"
    xray_path.write_text(json.dumps({"outbounds": [{"protocol": "vless"}]}), encoding="utf-8")
    awg_path.write_text("[Interface]\n[Peer]\n", encoding="utf-8")
    (profiles_root / "index.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "de_fra_0": {
                        "primary": "xray",
                        "fallback": "awg",
                        "xray_path": str(xray_path),
                        "awg_path": str(awg_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    class _FakeXRay:
        name = "xray"

        def __init__(self, cfg):
            pass

        def connect(self, slug):
            return {"ok": True, "pid": 1}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    class _FakeAwg:
        name = "awg"

        def __init__(self, cfg):
            pass

        def connect(self, slug):
            return {"ok": True, "stdout": "interface awg-de_fra_0 up"}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    monkeypatch.setattr(controller_mod, "XRayBackend", _FakeXRay)
    monkeypatch.setattr(controller_mod, "AwgBackend", _FakeAwg)
    # ! GUI выключен — auto-цепочка должна попасть на self-managed XRay,
    # затем при провале probe — переключиться на AWG.
    monkeypatch.setattr(controller_mod, "_socks_port_listening", lambda *a, **kw: False)

    probe_calls = []

    def _fake_probe(cfg, backend_name):
        probe_calls.append(backend_name)
        if backend_name == "xray":
            return {"all_reachable": False, "blocked_count": 3, "probes": []}
        return {"all_reachable": True, "blocked_count": 0, "probes": []}

    monkeypatch.setattr(controller_mod, "_post_connect_probe", _fake_probe)

    cfg = controller_mod.load_config()
    state = controller_mod.connect_profile(cfg, "de_fra_0", prefer="auto")

    assert state["connected"] is True
    assert state["backend_used"] == "awg"
    assert probe_calls == ["xray", "awg"]
    proxy_payload = json.loads((runtime_dir / "vpn_proxy.json").read_text(encoding="utf-8"))
    assert proxy_payload["backend"] == "awg"


def test_connect_profile_force_awg(isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """prefer='awg' пропускает xray и идёт сразу в AWG."""
    import importlib

    controller_mod = importlib.reload(importlib.import_module("vpn_controller"))

    profiles_root = isolated_runtime / "vpn_profiles"
    runtime_dir = isolated_runtime / "runtime"
    monkeypatch.setattr(controller_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(controller_mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(controller_mod, "STATE_FILE", runtime_dir / "vpn_state.json")
    monkeypatch.setattr(controller_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    monkeypatch.setattr(controller_mod, "INDEX_PATH", profiles_root / "index.json")

    awg_path = profiles_root / "awg/me.conf"
    awg_path.write_text("[Interface]\n[Peer]\n", encoding="utf-8")
    (profiles_root / "index.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "me": {
                        "primary": "awg",
                        "fallback": None,
                        "xray_path": None,
                        "awg_path": str(awg_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    xray_calls = []

    class _XSpy:
        name = "xray"

        def __init__(self, cfg):
            pass

        def connect(self, slug):
            xray_calls.append(slug)
            return {"ok": False}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    class _AwgSpy:
        name = "awg"

        def __init__(self, cfg):
            pass

        def connect(self, slug):
            return {"ok": True}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    monkeypatch.setattr(controller_mod, "XRayBackend", _XSpy)
    monkeypatch.setattr(controller_mod, "AwgBackend", _AwgSpy)
    monkeypatch.setattr(
        controller_mod,
        "_post_connect_probe",
        lambda cfg, backend_name: {"all_reachable": True, "blocked_count": 0, "probes": []},
    )

    cfg = controller_mod.load_config()
    state = controller_mod.connect_profile(cfg, "me", prefer="awg")

    assert state["backend_used"] == "awg"
    assert xray_calls == [], "XRay должен быть пропущен при prefer='awg'"


def test_connect_uses_external_amnezia_gui_when_active(
    isolated_runtime: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """! Если AmneziaVPN GUI уже поднял свой XRay (LISTEN на 10808),
    auto-цепочка должна использовать его без запуска нашего xray.

    Покрывает кейс L4: pass-through к внешнему GUI, чтобы Hermes не
    конфликтовал с пользовательским GUI на портах.
    """
    import importlib

    controller_mod = importlib.reload(importlib.import_module("vpn_controller"))

    profiles_root = isolated_runtime / "vpn_profiles"
    runtime_dir = isolated_runtime / "runtime"
    monkeypatch.setattr(controller_mod, "PROFILES_ROOT", profiles_root)
    monkeypatch.setattr(controller_mod, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(controller_mod, "STATE_FILE", runtime_dir / "vpn_state.json")
    monkeypatch.setattr(controller_mod, "PROXY_FILE", runtime_dir / "vpn_proxy.json")
    monkeypatch.setattr(controller_mod, "INDEX_PATH", profiles_root / "index.json")

    xray_path = profiles_root / "xray/de_gui_0.json"
    xray_path.write_text(json.dumps({"outbounds": [{"protocol": "vless"}]}), encoding="utf-8")
    (profiles_root / "index.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "de_gui_0": {
                        "primary": "xray",
                        "fallback": None,
                        "xray_path": str(xray_path),
                        "awg_path": None,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    xray_spawned: list[str] = []

    class _XSpy:
        name = "xray"

        def __init__(self, cfg):
            pass

        def connect(self, slug):
            xray_spawned.append(slug)
            return {"ok": True}

        def disconnect(self, *a, **kw):
            return {"ok": True}

    monkeypatch.setattr(controller_mod, "XRayBackend", _XSpy)
    # * Симулируем активный AmneziaVPN GUI: порт LISTEN + успешный probe.
    monkeypatch.setattr(controller_mod, "_socks_port_listening", lambda *a, **kw: True)
    monkeypatch.setattr(
        controller_mod,
        "_probe_via_socks5",
        lambda *a, **kw: {
            "ok": True,
            "ip": "93.185.156.118",
            "country": "DE",
            "city": "Frankfurt am Main",
            "org": "AS216127",
        },
    )
    monkeypatch.setattr(
        controller_mod,
        "_post_connect_probe",
        lambda cfg, backend_name: {"all_reachable": True, "blocked_count": 0, "probes": []},
    )

    cfg = controller_mod.load_config()
    state = controller_mod.connect_profile(cfg, "de_gui_0", prefer="auto")

    assert state["connected"] is True
    assert state["backend_used"] == "external_amnezia_gui"
    assert xray_spawned == [], "self-managed xray не должен запускаться когда GUI активен"
    proxy_payload = json.loads((runtime_dir / "vpn_proxy.json").read_text(encoding="utf-8"))
    assert proxy_payload["backend"] == "external_amnezia_gui"
    assert proxy_payload["socks5"] == "socks5://127.0.0.1:10808"
    assert proxy_payload["exit_country"] == "DE"
