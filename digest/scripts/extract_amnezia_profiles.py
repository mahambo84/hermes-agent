#!/usr/bin/env python3
"""
extract_amnezia_profiles.py — нормализатор Amnezia VPN-профилей (L2).

Поддерживает три источника:

* `imports/*.vpn`        — нативный Amnezia URL-формат (`vpn://<base64url>` →
                           zlib-decompress → JSON с массивом `containers`).
                           Один .vpn-файл может содержать сразу XRay и
                           AmneziaWG 2.0 для одного сервера.
* `imports/xray/*.json`  — готовый Xray-core JSON.
* `imports/awg/*.conf`   — готовый AmneziaWG INI.

Каждый источник нормализуется и кладётся в `digest/vpn_profiles/xray/`
или `digest/vpn_profiles/awg/`. После прогона строится `index.json` со
связкой `slug -> {primary, fallback, xray_path, awg_path}`.

* Для XRay: навязываем стандартные inbound на 127.0.0.1:10808 (socks) и
  127.0.0.1:10809 (http), добавляем `outbounds.direct` и базовое
  routing — Hermes-shim-конвенция.
* Для AmneziaWG: проверяем наличие AmneziaWG 2.0 маркеров (Jc/Jmin/Jmax/
  S1/S2/H1..H4); если их нет — предупреждение, но импорт продолжается.

Slug-стратегия:
* Для .vpn: latin-translit description + последние 2 октета hostName
  (например `germaniya_156_118`). Это объединяет XRay и AWG из разных
  файлов в один профиль, если они указывают на один сервер.
* Для xray/awg/-импортов: slug из имени файла без расширения.

CLI:
    python3 extract_amnezia_profiles.py            # обработать imports/
    python3 extract_amnezia_profiles.py --list     # показать текущий index.json
    python3 extract_amnezia_profiles.py --dry-run  # без перемещений

Скрипт безопасен для повторных запусков.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
PROFILES_ROOT = DIGEST_ROOT / "vpn_profiles"
IMPORTS_ROOT = PROFILES_ROOT / "imports"
INDEX_PATH = PROFILES_ROOT / "index.json"

XRAY_OUT = PROFILES_ROOT / "xray"
AWG_OUT = PROFILES_ROOT / "awg"

XRAY_INBOUND_SOCKS_PORT = 10808
XRAY_INBOUND_HTTP_PORT = 10809

AWG_REQUIRED_MARKERS = ("Jc", "Jmin", "Jmax", "S1", "S2")


def _slugify(name: str) -> str:
    base = Path(name).stem.lower()
    slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return slug or "profile"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_dirs() -> None:
    for path in (XRAY_OUT, AWG_OUT, IMPORTS_ROOT / "xray", IMPORTS_ROOT / "awg"):
        path.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def _normalize_xray(raw: dict) -> dict:
    """Перезаписываем inbounds на стандартные локальные порты Hermes."""
    cfg = json.loads(json.dumps(raw))
    if "outbounds" not in cfg or not isinstance(cfg["outbounds"], list) or not cfg["outbounds"]:
        raise ValueError("xray config missing or empty 'outbounds'")
    cfg["inbounds"] = [
        {
            "tag": "socks-in",
            "listen": "127.0.0.1",
            "port": XRAY_INBOUND_SOCKS_PORT,
            "protocol": "socks",
            "settings": {"udp": True, "auth": "noauth"},
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        },
        {
            "tag": "http-in",
            "listen": "127.0.0.1",
            "port": XRAY_INBOUND_HTTP_PORT,
            "protocol": "http",
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        },
    ]
    cfg.setdefault("log", {"loglevel": "warning"})
    cfg.setdefault("dns", {"servers": ["1.1.1.1", "8.8.8.8"]})
    if "routing" not in cfg:
        cfg["routing"] = {
            "domainStrategy": "AsIs",
            "rules": [
                {
                    "type": "field",
                    "ip": ["geoip:private"],
                    "outboundTag": "direct",
                }
            ],
        }
    have_direct = any(o.get("tag") == "direct" for o in cfg["outbounds"])
    if not have_direct:
        cfg["outbounds"].append({"tag": "direct", "protocol": "freedom"})
    return cfg


def _validate_awg(text: str) -> tuple[bool, list[str]]:
    """Валидация AmneziaWG 2.0 конфига. Возвращает (ok, missing_markers)."""
    if "[Interface]" not in text or "[Peer]" not in text:
        return False, ["Interface_or_Peer_missing"]
    missing = [m for m in AWG_REQUIRED_MARKERS if not re.search(rf"^\s*{m}\s*=", text, re.M)]
    return len(missing) == 0, missing


_TRANSLIT_RU = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _translit(text: str) -> str:
    out = []
    for ch in text.lower():
        if ch in _TRANSLIT_RU:
            out.append(_TRANSLIT_RU[ch])
        elif ch.isascii():
            out.append(ch)
        else:
            out.append("_")
    return "".join(out)


def _slug_from_payload(payload: dict, fallback_stem: str) -> str:
    """Строим slug из description + последних двух октетов hostName.

    * Это позволяет .vpn-файлам с одним сервером (но разными протоколами)
      попасть в один slug и слиться в `index.json` как primary+fallback.
    """
    desc = (payload.get("description") or "").strip()
    host = (payload.get("hostName") or "").strip()
    parts: list[str] = []
    if desc:
        parts.append(_translit(desc))
    if host:
        # IPv4: берём последние 2 октета; иначе — slug из домена.
        m = re.match(r"^(?:\d{1,3}\.){2}(\d{1,3})\.(\d{1,3})$", host)
        if m:
            parts.append(f"{m.group(1)}_{m.group(2)}")
        else:
            parts.append(_translit(host))
    if not parts:
        parts.append(fallback_stem)
    return _slugify("_".join(parts))


def _decode_vpn_url(url: str) -> dict | None:
    """Декодирует Amnezia `vpn://<base64url>` в JSON-payload."""
    if not url.startswith("vpn://"):
        return None
    b64 = url[6:].strip()
    b64 += "=" * (-len(b64) % 4)
    try:
        raw = base64.urlsafe_b64decode(b64)
        decompressed = zlib.decompress(raw[4:])
        return json.loads(decompressed.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _build_awg_ini(payload: dict, awg_block: dict) -> str:
    """Собирает AmneziaWG 2.0 INI из payload+awg-блока.

    * Берёт DNS из верхнего уровня (`dns1`, `dns2`).
    * Все obfuscation-параметры (Jc/Jmin/Jmax/S1..S4/H1..H4/I1..I5)
      идут из awg.last_config (parsed JSON).
    """
    last_cfg = awg_block.get("last_config")
    if isinstance(last_cfg, str):
        try:
            inner = json.loads(last_cfg)
        except Exception:  # noqa: BLE001
            return last_cfg
    elif isinstance(last_cfg, dict):
        inner = last_cfg
    else:
        return ""

    interface_lines = ["[Interface]"]
    if inner.get("client_priv_key"):
        interface_lines.append(f"PrivateKey = {inner['client_priv_key']}")
    if inner.get("client_ip"):
        interface_lines.append(f"Address = {inner['client_ip']}/32")
    dns1 = payload.get("dns1") or "1.1.1.1"
    dns2 = payload.get("dns2") or "8.8.8.8"
    interface_lines.append(f"DNS = {dns1}, {dns2}")
    if inner.get("mtu"):
        interface_lines.append(f"MTU = {inner['mtu']}")
    for marker in ("Jc", "Jmin", "Jmax", "S1", "S2", "S3", "S4",
                   "H1", "H2", "H3", "H4", "I1", "I2", "I3", "I4", "I5"):
        v = inner.get(marker)
        if v not in (None, ""):
            interface_lines.append(f"{marker} = {v}")

    peer_lines = ["", "[Peer]"]
    if inner.get("server_pub_key"):
        peer_lines.append(f"PublicKey = {inner['server_pub_key']}")
    if inner.get("psk_key"):
        peer_lines.append(f"PresharedKey = {inner['psk_key']}")
    allowed = inner.get("allowed_ips") or ["0.0.0.0/0", "::/0"]
    peer_lines.append(f"AllowedIPs = {', '.join(allowed)}")
    host = inner.get("hostName") or payload.get("hostName")
    port = inner.get("port") or awg_block.get("port")
    if host and port:
        peer_lines.append(f"Endpoint = {host}:{port}")
    keepalive = inner.get("persistent_keep_alive") or "25"
    peer_lines.append(f"PersistentKeepalive = {keepalive}")
    return "\n".join(interface_lines + peer_lines) + "\n"


def _process_vpn_imports(dry_run: bool) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Декодирует все `imports/*.vpn` и раскладывает контейнеры по xray/ и awg/."""
    src = IMPORTS_ROOT
    xray_added: dict[str, dict[str, Any]] = {}
    awg_added: dict[str, dict[str, Any]] = {}
    if not src.exists():
        return xray_added, awg_added
    for file in sorted(src.glob("*.vpn")):
        text = file.read_text(encoding="utf-8").strip()
        payload = _decode_vpn_url(text)
        if not payload:
            print(f"  [skip] {file.name}: cannot decode vpn://", file=sys.stderr)
            continue
        slug = _slug_from_payload(payload, fallback_stem=file.stem)
        for container in payload.get("containers", []) or []:
            ctype = (container.get("container") or "").lower()
            # XRay: ключ "xray" с last_config-JSON-строкой.
            if ctype.startswith("amnezia-xray") and isinstance(container.get("xray"), dict):
                xray_block = container["xray"]
                last_cfg = xray_block.get("last_config")
                if isinstance(last_cfg, str):
                    try:
                        raw = json.loads(last_cfg)
                    except Exception as exc:  # noqa: BLE001
                        print(f"  [skip] {file.name} xray.last_config invalid JSON: {exc}", file=sys.stderr)
                        continue
                elif isinstance(last_cfg, dict):
                    raw = last_cfg
                else:
                    print(f"  [skip] {file.name} xray.last_config missing", file=sys.stderr)
                    continue
                try:
                    normalized = _normalize_xray(raw)
                except Exception as exc:  # noqa: BLE001
                    print(f"  [skip] {file.name} xray normalize: {exc}", file=sys.stderr)
                    continue
                target = XRAY_OUT / f"{slug}.json"
                if not dry_run:
                    target.write_text(
                        json.dumps(normalized, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    try:
                        os.chmod(target, 0o600)
                    except OSError:
                        pass
                xray_added[slug] = {"xray_path": str(target), "imported_from": file.name}
                print(f"  [vpn->xray] {file.name} -> {target.name}")
            # AmneziaWG 2.0: container amnezia-awg2 (или amnezia-awg для legacy).
            elif (ctype.startswith("amnezia-awg") or ctype == "wireguard") and isinstance(
                container.get("awg") or container.get("wireguard"), dict
            ):
                awg_block = container.get("awg") or container.get("wireguard")
                ini_text = _build_awg_ini(payload, awg_block)
                ok, missing = _validate_awg(ini_text)
                if not ok:
                    print(
                        f"  [warn] {file.name} awg INI отсутствуют маркеры {missing}; импортируем как есть.",
                        file=sys.stderr,
                    )
                target = AWG_OUT / f"{slug}.conf"
                if not dry_run:
                    target.write_text(ini_text, encoding="utf-8")
                    try:
                        os.chmod(target, 0o600)
                    except OSError:
                        pass
                awg_added[slug] = {
                    "awg_path": str(target),
                    "imported_from": file.name,
                    "awg2_markers_ok": ok,
                }
                print(f"  [vpn->awg ] {file.name} -> {target.name}")
            else:
                print(f"  [info] {file.name} container '{ctype}' skipped (unsupported)", file=sys.stderr)
        if not dry_run:
            # ! Архивируем .vpn в imports/processed/ чтобы повторный прогон не дублировал.
            archive = src / "processed"
            archive.mkdir(parents=True, exist_ok=True)
            file.replace(archive / file.name)
    return xray_added, awg_added


def _process_xray_imports(dry_run: bool) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    src = IMPORTS_ROOT / "xray"
    if not src.exists():
        return out
    for file in sorted(src.glob("*.json")):
        slug = _slugify(file.name)
        try:
            raw = json.loads(file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"  [skip] {file.name}: invalid JSON ({exc})", file=sys.stderr)
            continue
        try:
            normalized = _normalize_xray(raw)
        except Exception as exc:  # noqa: BLE001
            print(f"  [skip] {file.name}: {exc}", file=sys.stderr)
            continue
        target = XRAY_OUT / f"{slug}.json"
        if not dry_run:
            target.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
            file.unlink()
        out[slug] = {"xray_path": str(target), "imported_from": file.name}
        print(f"  [xray] {file.name} -> {target.name}")
    return out


def _process_awg_imports(dry_run: bool) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    src = IMPORTS_ROOT / "awg"
    if not src.exists():
        return out
    for file in sorted(src.glob("*.conf")):
        slug = _slugify(file.name)
        text = file.read_text(encoding="utf-8")
        ok, missing = _validate_awg(text)
        if not ok:
            print(
                f"  [warn] {file.name}: missing AWG 2.0 markers {missing}; "
                "это похоже на классический WG. Импортируем как есть, но "
                "обфускации не будет.",
                file=sys.stderr,
            )
        target = AWG_OUT / f"{slug}.conf"
        if not dry_run:
            shutil.copy2(file, target)
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
            file.unlink()
        out[slug] = {"awg_path": str(target), "imported_from": file.name, "awg2_markers_ok": ok}
        print(f"  [awg ] {file.name} -> {target.name}")
    return out


def _existing_profile(slug: str, kind: str) -> str | None:
    """Если файл уже лежит в {xray,awg}/, возвращаем путь."""
    target = (XRAY_OUT if kind == "xray" else AWG_OUT) / (
        f"{slug}.json" if kind == "xray" else f"{slug}.conf"
    )
    return str(target) if target.exists() else None


def build_index(xray_added: dict, awg_added: dict, dry_run: bool) -> dict:
    slugs: set[str] = set()
    slugs.update(p.stem for p in XRAY_OUT.glob("*.json"))
    slugs.update(p.stem for p in AWG_OUT.glob("*.conf"))
    slugs.update(xray_added.keys())
    slugs.update(awg_added.keys())

    index: dict[str, Any] = {
        "generated_at": _now_iso(),
        "profiles": {},
    }
    for slug in sorted(slugs):
        xray_path = (XRAY_OUT / f"{slug}.json")
        awg_path = (AWG_OUT / f"{slug}.conf")
        has_xray = xray_path.exists() or slug in xray_added
        has_awg = awg_path.exists() or slug in awg_added
        if has_xray:
            primary, fallback = "xray", "awg" if has_awg else None
        elif has_awg:
            primary, fallback = "awg", None
        else:
            continue
        index["profiles"][slug] = {
            "primary": primary,
            "fallback": fallback,
            "xray_path": str(xray_path) if has_xray else None,
            "awg_path": str(awg_path) if has_awg else None,
            "awg2_markers_ok": awg_added.get(slug, {}).get("awg2_markers_ok"),
        }
    if not dry_run:
        INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(INDEX_PATH, 0o600)
        except OSError:
            pass
    return index


def show_index() -> int:
    if not INDEX_PATH.exists():
        print("index.json отсутствует — экспорт ещё не запущен", file=sys.stderr)
        return 1
    data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Amnezia profile extractor")
    parser.add_argument("--dry-run", action="store_true", help="не перемещать файлы")
    parser.add_argument("--list", action="store_true", help="показать текущий index.json")
    args = parser.parse_args()

    if args.list:
        return show_index()

    _ensure_dirs()
    print(f"[*] импорт из {IMPORTS_ROOT}")
    # * .vpn-файлы обрабатываем первыми — они могут принести сразу xray+awg.
    vpn_xray_added, vpn_awg_added = _process_vpn_imports(args.dry_run)
    xray_added = _process_xray_imports(args.dry_run)
    awg_added = _process_awg_imports(args.dry_run)
    # ! Объединяем результаты по slug; .vpn-импорты имеют приоритет источника.
    xray_added = {**xray_added, **vpn_xray_added}
    awg_added = {**awg_added, **vpn_awg_added}
    index = build_index(xray_added, awg_added, args.dry_run)

    summary = {
        "imports_processed": {
            "vpn_xray": len(vpn_xray_added),
            "vpn_awg": len(vpn_awg_added),
            "xray": len(xray_added) - len(vpn_xray_added),
            "awg": len(awg_added) - len(vpn_awg_added),
        },
        "total_profiles": len(index["profiles"]),
        "primary_xray": sum(1 for p in index["profiles"].values() if p["primary"] == "xray"),
        "primary_awg_only": sum(1 for p in index["profiles"].values() if p["primary"] == "awg"),
        "index_path": str(INDEX_PATH),
        "dry_run": args.dry_run,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
