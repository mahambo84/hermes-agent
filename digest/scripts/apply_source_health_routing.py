#!/usr/bin/env python3
"""Apply source-health recommendations to sources.yaml.

Идёт по runtime/source_health_latest.json и:
* handle_resolve:<new>     → обновляет telegram_handle и url
* vpn_first                → устанавливает fetch_profile='playwright_stealth_geo'
* retry_with_render        → переключает fetch_profile с static_http на playwright_stealth
* requires_mtproto_login   → ничего не меняет, только подсвечивает в summary
* disable_or_replace       → ставит флаг enabled: false (мягкое отключение)

Безопасность:
* Делает backup в backups/sources_yaml/sources.yaml.<ts>.bak
* Без --apply работает как dry-run.
* Не удаляет записи; только меняет поля.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import yaml  # type: ignore

ROOT = Path("/home/maksim/.hermes/digest")
SOURCES_FILE = ROOT / "sources.yaml"
HEALTH_FILE = ROOT / "runtime" / "source_health_latest.json"
BACKUPS_DIR = Path("/home/maksim/.hermes/backups/sources_yaml")


def _backup() -> Path:
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    target = BACKUPS_DIR / f"sources.yaml.{ts}.bak"
    shutil.copy2(SOURCES_FILE, target)
    return target


def _by_id(catalog: list[dict]) -> dict[str, dict]:
    return {e.get("id"): e for e in catalog if isinstance(e, dict)}


def _apply_recommendation(entry: dict, recommendation: str, result: dict) -> list[str]:
    """Возвращает список строковых diff-описаний изменений."""
    diffs: list[str] = []
    if recommendation.startswith("handle_resolve:"):
        new_handle = recommendation.split(":", 1)[1]
        if new_handle and entry.get("telegram_handle") != new_handle:
            old = entry.get("telegram_handle")
            entry["telegram_handle"] = new_handle
            entry["url"] = f"https://t.me/{new_handle.lstrip('@')}"
            diffs.append(f"handle: {old} -> {new_handle}")
    elif recommendation == "vpn_first":
        if entry.get("fetch_profile") != "playwright_stealth_geo":
            old = entry.get("fetch_profile")
            entry["fetch_profile"] = "playwright_stealth_geo"
            diffs.append(f"fetch_profile: {old} -> playwright_stealth_geo")
        if not (entry.get("geo_profile") and entry.get("geo_profile") != "none"):
            entry.setdefault("geo_profile", "de_eu")
            diffs.append("geo_profile: -> de_eu (default)")
    elif recommendation == "retry_with_render":
        if entry.get("fetch_profile") in {None, "static_http"}:
            old = entry.get("fetch_profile")
            entry["fetch_profile"] = "playwright_stealth"
            diffs.append(f"fetch_profile: {old} -> playwright_stealth")
    elif recommendation == "disable_or_replace":
        if entry.get("enabled") is not False:
            entry["enabled"] = False
            entry["disabled_reason"] = result.get("reason") or "unreachable"
            diffs.append("enabled: -> false")
    elif recommendation == "requires_mtproto_login":
        # ! Никаких авто-изменений: пользователь должен вручную залогиниться.
        pass
    return diffs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Применить изменения (иначе dry-run).")
    parser.add_argument("--health", default=str(HEALTH_FILE))
    args = parser.parse_args()

    health = json.loads(Path(args.health).read_text(encoding="utf-8"))
    data = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8"))
    catalog = data.get("source_catalog") or []
    by_id = _by_id(catalog)

    plan: list[dict] = []
    for row in health.get("results", []):
        sid = row.get("id")
        rec = row.get("recommendation", "ok")
        if rec == "ok" or sid not in by_id:
            continue
        entry = by_id[sid]
        diffs = _apply_recommendation(entry, rec, row.get("result") or {})
        if diffs:
            plan.append({"id": sid, "recommendation": rec, "diffs": diffs})

    print(f"Total proposed changes: {len(plan)}")
    for item in plan:
        print(f"- {item['id']} [{item['recommendation']}]")
        for d in item["diffs"]:
            print(f"    {d}")

    if not plan:
        print("No-op.")
        return 0
    if not args.apply:
        print("\n(dry-run; use --apply to write)")
        return 0
    backup_path = _backup()
    SOURCES_FILE.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"\nApplied {len(plan)} changes; backup: {backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
