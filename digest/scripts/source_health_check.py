#!/usr/bin/env python3
"""Health-check всех источников из source_catalog.

Идёт по каталогу и для каждого источника проверяет доступность по типу:
* RSS / website  — fetch_with_render (auto)
* Telegram       — MTProto если доступен, иначе t.me/s/
* Manual         — пропуск (always reachable)

Артефакты:
* runtime/source_health_latest.json — машинно-читаемый отчёт
* runtime/source_health_latest.md   — человекочитаемая сводка с
*   рекомендациями (handle-resolve, vpn_first, disable).

CLI:
    python3 source_health_check.py [--catalog PATH] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

# * Делаем модуль самодостаточным — сами загружаем sources.yaml.
import yaml  # type: ignore

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import collect_sources as cs  # noqa: E402

DEFAULT_CATALOG = ROOT / "sources.yaml"
RUNTIME_DIR = ROOT / "runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
HEALTH_JSON = RUNTIME_DIR / "source_health_latest.json"
HEALTH_MD = RUNTIME_DIR / "source_health_latest.md"


def load_catalog(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("source_catalog") or []


def _check_web(entry: dict) -> dict:
    url = entry.get("url") or ""
    if not url:
        return {"reachable": False, "reason": "no_url"}
    start = perf_counter()
    ok, resp = cs.fetch_with_render(url, fetch_profile="auto", timeout_sec=8, render_timeout_s=20)
    elapsed = int((perf_counter() - start) * 1000)
    if ok:
        body_size = len(resp.get("body", b"") or b"")
        return {
            "reachable": True,
            "elapsed_ms": elapsed,
            "status_code": resp.get("status_code"),
            "via": resp.get("via", "urllib"),
            "body_size": body_size,
            "fetch_profile_used": resp.get("fetch_profile"),
        }
    return {
        "reachable": False,
        "elapsed_ms": elapsed,
        "reason": resp.get("error", "unknown"),
    }


def _check_telegram(entry: dict, mtproto_client) -> dict:
    handle = entry.get("telegram_handle") or ""
    if not handle:
        return {"reachable": False, "reason": "no_handle"}
    if mtproto_client is not None:
        try:
            posts = mtproto_client.get_recent_posts(handle, limit=5)
            if posts:
                return {
                    "reachable": True,
                    "via": "mtproto",
                    "items_count": len(posts),
                    "last_post_at": posts[0].posted_at_utc if posts else None,
                }
            # ! handle resolve hint
            name = entry.get("name") or ""
            suggestion = None
            if name:
                cands = mtproto_client.resolve_handle(name)
                top = next(
                    (c for c in cands if c.get("username") and c["username"] != handle.lstrip("@")),
                    None,
                )
                suggestion = f"@{top['username']}" if top else None
            return {
                "reachable": False,
                "via": "mtproto",
                "reason": "no_recent_posts_or_invalid_handle",
                "suggested_handle": suggestion,
            }
        except Exception as exc:  # noqa: BLE001
            return {"reachable": False, "via": "mtproto", "reason": str(exc)[:200]}
    # * Fallback: t.me/s/
    url = f"https://t.me/s/{handle.lstrip('@')}"
    ok, resp = cs.http_get(url, timeout_sec=4)
    if not ok:
        return {"reachable": False, "via": "tme_static", "reason": resp.get("error")}
    items = cs.extract_telegram_items_count(resp.get("body", b""), handle)
    return {
        "reachable": items > 0,
        "via": "tme_static",
        "items_count": items,
    }


def _recommend(entry: dict, result: dict) -> str:
    """На основе результата делаем эксплицитный совет."""
    if result.get("reachable"):
        return "ok"
    sug = result.get("suggested_handle")
    if sug:
        return f"handle_resolve:{sug}"
    if entry.get("type") == "telegram" and entry.get("access_profile") == "auth_required":
        return "requires_mtproto_login"
    if (entry.get("fallback_mode") or "").startswith("vpn"):
        return "vpn_first"
    if entry.get("type") in {"website", "rss"}:
        return "retry_with_render"
    return "disable_or_replace"


def health_report(catalog: list[dict], limit: int | None = None, *, use_mtproto: bool = True) -> dict:
    """Аудит источников.

    * `use_mtproto=True` (default) — для Telegram-каналов сначала пытаемся
      через MTProto (Pyrogram), при отсутствии сессии или ошибке — fallback
      на t.me/s/ через static HTTP.
    * `use_mtproto=False` — пропускаем MTProto и сразу идём через t.me/s/.
      Полезно для cron-задач: t.me/s/ не подвержен event-loop-багам Pyrogram
      и работает стабильнее в многопоточном health-check.
    """
    items = catalog[: limit or len(catalog)]
    mtproto = None
    if use_mtproto:
        try:
            from telegram_mtproto_client import get_default_client  # type: ignore

            mtproto = get_default_client()
            if not mtproto.is_available():
                mtproto = None
        except Exception:  # noqa: BLE001
            mtproto = None

    web_entries: list[dict] = []
    tg_entries: list[dict] = []
    manual_entries: list[dict] = []
    for e in items:
        t = e.get("type")
        if t in {"rss", "website"}:
            web_entries.append(e)
        elif t == "telegram":
            tg_entries.append(e)
        elif t == "manual":
            manual_entries.append(e)

    results: list[dict] = []
    # * Параллельный fetch web/rss
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_check_web, e): e for e in web_entries}
        for fut in as_completed(futures):
            e = futures[fut]
            r = fut.result()
            results.append(
                {
                    "id": e.get("id"),
                    "name": e.get("name"),
                    "url": e.get("url"),
                    "type": e.get("type"),
                    "class": e.get("class"),
                    "result": r,
                    "recommendation": _recommend(e, r),
                }
            )
    # * Telegram — последовательно (Pyrogram one-loop)
    for e in tg_entries:
        r = _check_telegram(e, mtproto)
        results.append(
            {
                "id": e.get("id"),
                "name": e.get("name"),
                "url": e.get("url"),
                "telegram_handle": e.get("telegram_handle"),
                "type": e.get("type"),
                "class": e.get("class"),
                "result": r,
                "recommendation": _recommend(e, r),
            }
        )
    for e in manual_entries:
        results.append(
            {
                "id": e.get("id"),
                "name": e.get("name"),
                "type": "manual",
                "class": e.get("class"),
                "result": {"reachable": True, "via": "manual"},
                "recommendation": "ok",
            }
        )
    reachable = sum(1 for r in results if r["result"].get("reachable"))
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "checked": len(results),
        "reachable": reachable,
        "unreachable": len(results) - reachable,
        "mtproto_active": mtproto is not None,
        "results": results,
    }


def render_markdown(report: dict) -> str:
    lines: list[str] = [
        "# Source Health Report",
        f"_generated: {report['generated_at_utc']}_",
        "",
        f"- checked: **{report['checked']}**",
        f"- reachable: **{report['reachable']}**",
        f"- unreachable: **{report['unreachable']}**",
        f"- mtproto_active: **{report['mtproto_active']}**",
        "",
        "## Failures (detailed)",
        "",
    ]
    failures = [r for r in report["results"] if not r["result"].get("reachable")]
    if not failures:
        lines.append("_All sources reachable._")
    else:
        lines.append("| id | type | class | reason | recommendation |")
        lines.append("|----|------|-------|--------|---------------|")
        for r in failures:
            reason = (r["result"].get("reason") or "").replace("|", "/")[:120]
            lines.append(
                f"| {r['id']} | {r['type']} | {r['class']} | {reason} | "
                f"{r['recommendation']} |"
            )
    lines.append("")
    lines.append("## Recommendations summary")
    counts: dict[str, int] = {}
    for r in report["results"]:
        counts[r["recommendation"]] = counts.get(r["recommendation"], 0) + 1
    for rec, n in sorted(counts.items(), key=lambda x: -x[1]):
        lines.append(f"- **{rec}**: {n}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--no-mtproto",
        action="store_true",
        help=(
            "Не использовать MTProto-клиент для Telegram-каналов; всегда "
            "ходить через t.me/s/ static. Стабильнее для cron, обходит "
            "Pyrogram event-loop bug в многопоточном вызове."
        ),
    )
    args = parser.parse_args()
    catalog = load_catalog(Path(args.catalog))
    report = health_report(catalog, limit=args.limit, use_mtproto=not args.no_mtproto)
    HEALTH_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    HEALTH_MD.write_text(render_markdown(report), encoding="utf-8")
    print(
        f"checked={report['checked']} reachable={report['reachable']} "
        f"unreachable={report['unreachable']} mtproto={report['mtproto_active']}",
        file=sys.stderr,
    )
    print(f"json: {HEALTH_JSON}")
    print(f"md:   {HEALTH_MD}")
    return 0 if report["unreachable"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
