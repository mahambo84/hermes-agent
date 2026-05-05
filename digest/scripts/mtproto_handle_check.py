#!/usr/bin/env python3
"""
mtproto_handle_check.py — индивидуальная диагностика Telegram-handle через
MTProto (Pyrogram).

* Использует НАТИВНЫЙ async-API Pyrogram: один Client, одна async with
  сессия, все handle-проверки выполняются последовательно внутри одной
  корутины. Это единственный надёжный паттерн для Pyrogram — синхронные
  обёртки `_run()` страдают от `Task attached to different loop`.
* На входе: список handle (CLI или из source_health_latest.json).
* На выходе: для каждого handle — статус существования, метаданные,
  количество свежих постов, рекомендация.

CLI:
    python3 mtproto_handle_check.py @handle1 @handle2 ...
    python3 mtproto_handle_check.py --from-health   # читает проблемные
                                                    # из source_health_latest.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEALTH_JSON = ROOT / "runtime" / "source_health_latest.json"

try:
    from pyrogram import Client  # type: ignore
    from pyrogram.errors import (  # type: ignore
        UsernameInvalid,
        UsernameNotOccupied,
        FloodWait,
        ChannelPrivate,
        PeerIdInvalid,
    )
    PYROGRAM_OK = True
except ImportError:
    PYROGRAM_OK = False


SESSION_DIR = ROOT / "runtime" / "tg_sessions"
SESSION_NAME = os.environ.get("TELEGRAM_SESSION_NAME", "digest_user")


def _load_failing_telegram_from_health() -> list[dict]:
    if not HEALTH_JSON.exists():
        return []
    data = json.loads(HEALTH_JSON.read_text(encoding="utf-8"))
    out = []
    for r in data.get("results", []):
        if r.get("type") != "telegram":
            continue
        if r["result"].get("reachable"):
            continue
        out.append(
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "handle": r.get("telegram_handle") or "",
                "class": r.get("class"),
            }
        )
    return out


async def _check_one(client: "Client", handle: str, freshness_hours: int) -> dict:
    """Полный async-флоу для одного handle."""
    h = handle.lstrip("@")
    out: dict = {"handle": f"@{h}", "exists": False}
    # 1. get_chat — проверяет существование и доступ.
    try:
        chat = await client.get_chat(h)
    except UsernameNotOccupied:
        out["error"] = "username_not_occupied"
        return out
    except UsernameInvalid:
        out["error"] = "username_invalid"
        return out
    except (ChannelPrivate, PeerIdInvalid) as exc:
        out["error"] = f"private_or_invalid:{type(exc).__name__}"
        return out
    except FloodWait as fw:
        out["error"] = f"flood_wait_{fw.value}s"
        return out
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"get_chat:{type(exc).__name__}:{str(exc)[:100]}"
        return out
    out["exists"] = True
    out["chat_id"] = chat.id
    out["chat_type"] = str(chat.type).split(".")[-1].lower() if chat.type else None
    out["title"] = chat.title or chat.first_name or ""
    out["members"] = getattr(chat, "members_count", None)
    out["username"] = chat.username
    # 2. История.
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=freshness_hours)
        total = 0
        fresh = 0
        latest_iso = None
        async for msg in client.get_chat_history(h, limit=20):
            total += 1
            if not msg.date:
                continue
            ts = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
            if latest_iso is None:
                latest_iso = ts.isoformat()
            if ts >= cutoff:
                fresh += 1
        out["total_posts_fetched"] = total
        out["fresh_posts"] = fresh
        out["last_post_at"] = latest_iso
    except Exception as exc:  # noqa: BLE001
        out["posts_error"] = f"{type(exc).__name__}:{str(exc)[:100]}"
    return out


async def _run_all(targets: list[dict], freshness_hours: int) -> list[dict]:
    api_id = int(os.environ.get("TELEGRAM_API_ID", "0"))
    api_hash = os.environ.get("TELEGRAM_API_HASH", "")
    if api_id <= 0 or not api_hash:
        return [{"error": "TELEGRAM_API_ID / TELEGRAM_API_HASH not set in env"}]

    client = Client(
        name=SESSION_NAME,
        api_id=api_id,
        api_hash=api_hash,
        workdir=str(SESSION_DIR),
        in_memory=False,
        no_updates=True,
    )
    results: list[dict] = []
    async with client:
        for t in targets:
            h = t["handle"]
            if not h:
                continue
            r = await _check_one(client, h, freshness_hours)
            r["catalog_id"] = t.get("id")
            r["catalog_name"] = t.get("name")
            r["catalog_class"] = t.get("class")
            if not r.get("exists"):
                r["recommendation"] = "remove_or_manual_search"
            elif r.get("fresh_posts", 0) == 0:
                r["recommendation"] = "exists_but_stale"
            else:
                r["recommendation"] = "ok_via_mtproto"
            results.append(r)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handles", nargs="*", help="Telegram handle(s) e.g. @rybar")
    parser.add_argument("--from-health", action="store_true")
    parser.add_argument("--freshness-hours", type=int, default=72)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if not PYROGRAM_OK:
        print("pyrogram not installed", file=sys.stderr)
        return 1

    targets: list[dict] = []
    if args.from_health:
        targets.extend(_load_failing_telegram_from_health())
    for h in args.handles:
        targets.append({"id": None, "handle": h, "name": None, "class": None})

    if not targets:
        print("Nothing to check. Pass handles or --from-health.", file=sys.stderr)
        return 2

    results = asyncio.run(_run_all(targets, args.freshness_hours))

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0

    print(
        f"\n{'handle':<28} {'exists':<6} {'posts':<6} {'fresh':<6} "
        f"{'class':<5} {'recommendation':<22} {'title / error':<50}"
    )
    print("=" * 130)
    for r in results:
        title_or_err = r.get("title") or r.get("error") or ""
        print(
            f"  {r['handle']:<28} {str(r.get('exists', False)):<6} "
            f"{str(r.get('total_posts_fetched', '-')):<6} "
            f"{str(r.get('fresh_posts', '-')):<6} "
            f"{(r.get('catalog_class') or '-'):<5} "
            f"{r['recommendation']:<22} "
            f"{title_or_err[:50]}"
        )
    summary = {
        "ok_via_mtproto": sum(1 for r in results if r.get("recommendation") == "ok_via_mtproto"),
        "exists_but_stale": sum(1 for r in results if r.get("recommendation") == "exists_but_stale"),
        "remove_or_manual_search": sum(1 for r in results if r.get("recommendation") == "remove_or_manual_search"),
    }
    print("\nSummary:", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
