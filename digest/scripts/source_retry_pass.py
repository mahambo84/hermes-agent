#!/usr/bin/env python3
"""Priority retry and catalog_gap content collection for digest ingress."""

from __future__ import annotations

import os
from time import perf_counter
from typing import Any

from ingress_policy import IngressPolicy, build_catalog_index, cap_and_rank_merged_items


def collect_retry_targets(
    *,
    source_inventory: dict,
    source_queue: dict,
    rss_snapshot: dict,
    websites_snapshot: dict,
    telegram_snapshot: dict,
    policy: IngressPolicy,
) -> list[dict]:
    """Builds list of catalog entries to retry (C1/C2 failed or missing from merge)."""
    catalog = source_inventory.get("catalog") or []
    index = build_catalog_index(catalog)
    merged_links: set[str] = set()
    for it in rss_snapshot.get("items") or []:
        link = str(it.get("link") or "").strip().lower()
        if link:
            merged_links.add(link)

    attempted_ok: set[str] = set()
    for snap in (rss_snapshot, websites_snapshot, telegram_snapshot):
        for row in snap.get("per_source") or []:
            if row.get("status") == "ok" and row.get("source_id"):
                attempted_ok.add(str(row["source_id"]))

    targets: list[dict] = []
    seen_ids: set[str] = set()

    def _add(entry: dict, reason: str) -> None:
        sid = str(entry.get("id") or "").strip()
        if not sid or sid in seen_ids:
            return
        cls = str(entry.get("source_class") or entry.get("class") or "C3").upper()
        if cls not in {"C1", "C2"}:
            return
        seen_ids.add(sid)
        targets.append({**entry, "retry_reason": reason})

    for snap in (rss_snapshot, websites_snapshot, telegram_snapshot):
        if snap.get("budget_exhausted"):
            for row in snap.get("per_source") or []:
                if row.get("status") != "ok" and row.get("source_id"):
                    ent = index.get(str(row["source_id"]))
                    if ent:
                        _add(ent, "budget_exhausted_stage")
        for row in snap.get("per_source") or []:
            if row.get("status") == "error" and row.get("source_id"):
                ent = index.get(str(row["source_id"]))
                if ent:
                    _add(ent, "fetch_error")

    for row in source_queue.get("top_items") or []:
        if len(targets) >= policy.priority_retry_max_sources:
            break
        if not isinstance(row, dict):
            continue
        sid = str(row.get("id") or "").strip()
        cls = str(row.get("source_class") or row.get("class") or "C3").upper()
        if cls not in {"C1", "C2"} or sid in attempted_ok:
            continue
        ent = index.get(sid)
        if ent:
            _add(ent, "queue_priority_no_trace")

    return targets[: policy.priority_retry_max_sources]


def run_priority_retry_pass(
    collect_sources_mod: Any,
    *,
    targets: list[dict],
    policy: IngressPolicy,
    rss_feeds: list,
    websites: list,
    tg_channels: list,
) -> dict[str, Any]:
    """Second-wave fetch for failed/skipped C1/C2 sources."""
    cs = collect_sources_mod
    start = perf_counter()
    budget = max(30.0, policy.priority_retry_budget_sec)
    recovered: list[dict] = []
    attempted = 0
    still_failed_c1 = 0

    feed_by_url = {}
    feed_by_id = {}
    for f in rss_feeds or []:
        if isinstance(f, dict):
            feed_by_url[str(f.get("url") or "").strip()] = f
            feed_by_id[str(f.get("id") or f.get("source_id") or "").strip()] = f

    web_by_id = {}
    for w in websites or []:
        if isinstance(w, dict):
            web_by_id[str(w.get("id") or "").strip()] = w

    tg_by_handle = {}
    for ch in tg_channels or []:
        if isinstance(ch, dict):
            h = str(ch.get("telegram_handle") or "").strip().lower().lstrip("@")
            if h:
                tg_by_handle[h] = ch

    for entry in targets:
        if perf_counter() - start > budget:
            break
        attempted += 1
        sid = str(entry.get("id") or "")
        etype = str(entry.get("type") or "").lower()
        cls = str(entry.get("source_class") or "C3").upper()
        per_feed = int(policy.items_per_feed_by_class.get(cls, 5))

        try:
            if etype == "rss":
                feed = feed_by_id.get(sid) or feed_by_url.get(str(entry.get("url") or "").strip())
                if not feed:
                    continue
                url = str(feed.get("url") or entry.get("url") or "")
                result = cs.collect_single_feed(
                    url,
                    max(8, int(budget / max(len(targets), 1))),
                    feed.get("fetch_profile", "static_http"),
                    items_limit=per_feed,
                )
                if result.get("ok"):
                    for it in result.get("items") or []:
                        it = dict(it)
                        it["source_id"] = sid
                        recovered.append(it)
                elif cls == "C1":
                    still_failed_c1 += 1
            elif etype in {"website", "aggregator"}:
                site = web_by_id.get(sid)
                url = str((site or entry).get("url") or "")
                if not url:
                    continue
                prof = (site or entry).get("fetch_profile") or "auto"
                ok, response = cs.fetch_with_render(
                    url,
                    fetch_profile=prof,
                    timeout_sec=20,
                    render_timeout_s=30,
                )
                if not ok:
                    err = str(response.get("error") or "")
                    if "403" in err:
                        ok, response = cs.fetch_with_render(
                            url,
                            fetch_profile="flaresolverr",
                            timeout_sec=25,
                            render_timeout_s=35,
                        )
                if ok:
                    site_items = cs.extract_recent_items_from_website_html(
                        source_url=url,
                        html_bytes=response.get("body", b""),
                        limit=cs.WEBSITE_ITEMS_PER_SOURCE,
                    )
                    for it in site_items:
                        it = dict(it)
                        it["source_id"] = sid
                        recovered.append(it)
                elif cls == "C1":
                    still_failed_c1 += 1
            elif etype == "telegram":
                handle = str(entry.get("telegram_handle") or "").lstrip("@")
                ch = tg_by_handle.get(handle.lower())
                if not ch:
                    continue
                snap = cs.collect_telegram_snapshot([ch], min(60.0, budget - (perf_counter() - start)))
                for it in snap.get("items") or []:
                    it = dict(it)
                    it["source_id"] = sid
                    recovered.append(it)
        except Exception:  # noqa: BLE001
            if cls == "C1":
                still_failed_c1 += 1

    return {
        "enabled": policy.priority_retry_enabled,
        "attempted": attempted,
        "recovered_items": len(recovered),
        "still_failed_c1": still_failed_c1,
        "items": recovered,
        "budget_sec": budget,
        "elapsed_ms": int((perf_counter() - start) * 1000),
    }


def collect_catalog_gap_content(
    collect_sources_mod: Any,
    *,
    catalog: list[dict],
    existing_traces: dict,
    policy: IngressPolicy,
) -> dict[str, Any]:
    """Fetches real items for catalog entries missing from primary stages."""
    cs = collect_sources_mod
    start = perf_counter()
    budget = policy.catalog_gap_budget_sec
    per_source: list[dict] = []
    items: list[dict] = []

    if not policy.catalog_gap_collect_content:
        return {
            "status": "skipped",
            "collect_content": False,
            "items": [],
            "per_source": [],
        }

    for entry in catalog:
        if perf_counter() - start > budget:
            break
        sid = cs.normalize_text(entry.get("id", ""))
        surl = cs.normalize_text(entry.get("url", ""))
        shandle = cs.normalize_text(entry.get("telegram_handle", ""))
        if sid in existing_traces or surl in existing_traces or shandle in existing_traces:
            continue
        mode = cs.normalize_text(entry.get("collection_mode", "http"))
        etype = cs.normalize_text(entry.get("type", "")).lower()
        if etype == "manual" or mode == "manual":
            continue

        row_items: list[dict] = []
        status = "error"
        error = None
        try:
            if mode == "rss" or etype == "rss":
                url = surl
                if url:
                    res = cs.collect_single_feed(
                        url,
                        12,
                        entry.get("fetch_profile", "static_http"),
                        items_limit=int(
                            policy.items_per_feed_by_class.get(
                                str(entry.get("source_class") or entry.get("class") or "C3").upper(),
                                3,
                            )
                        ),
                    )
                    if res.get("ok"):
                        row_items = [dict(it, source_id=sid) for it in res.get("items") or []]
                        status = "ok" if row_items else "partial"
                    else:
                        error = res.get("error")
            elif etype == "telegram" and shandle:
                target = f"https://t.me/s/{shandle.lstrip('@')}"
                snap = cs.collect_telegram_snapshot(
                    [{"telegram_handle": shandle, "id": sid}],
                    min(45.0, budget - (perf_counter() - start)),
                )
                row_items = [dict(it, source_id=sid) for it in snap.get("items") or []]
                status = "ok" if row_items else "partial"
            elif surl and cs.is_http_url(surl):
                prof = entry.get("fetch_profile") or "auto"
                ok, response = cs.fetch_with_render(
                    surl,
                    fetch_profile=prof,
                    timeout_sec=15,
                    render_timeout_s=25,
                )
                if ok:
                    row_items = cs.extract_recent_items_from_website_html(
                        source_url=surl,
                        html_bytes=response.get("body", b""),
                        limit=cs.WEBSITE_ITEMS_PER_SOURCE,
                    )
                    row_items = [dict(it, source_id=sid) for it in row_items]
                    status = "ok" if row_items else "partial"
                else:
                    error = response.get("error")
            else:
                error = "unsupported_gap_entry"
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}:{exc}"

        per_source.append(
            {
                "source_id": sid,
                "url": surl or None,
                "telegram_handle": shandle or None,
                "attempted": True,
                "status": status,
                "items_count": len(row_items),
                "error": error,
                "fallback_used": "catalog_gap_collect",
            }
        )
        items.extend(row_items)

    failed = sum(1 for r in per_source if r.get("status") == "error")
    st = "ok" if failed == 0 else ("error" if failed == len(per_source) else "partial")
    return {
        "status": st,
        "checked": len(per_source),
        "failed": failed,
        "per_source": per_source,
        "items": items,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": perf_counter() - start > budget,
        "cutoff_reason": "catalog_gap_budget_exhausted" if perf_counter() - start > budget else None,
    }
