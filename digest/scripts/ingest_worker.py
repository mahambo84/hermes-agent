#!/usr/bin/env python3
"""Воркер ingest_queue: сообщение → normalize → dedup → candidates → evidence (через collect_sources)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import ingest_queue as _ingest_queue
from ingest_queue import (
    claim_pending_batch,
    finalize_claim,
    ingest_queue_enabled,
    ingest_queue_mode,
    queue_stats,
)

# * Пути артефактов — из модуля ingest_queue (не копия при import).
INGEST_STAGING_FILE = _ingest_queue.INGEST_STAGING_FILE
INGEST_CANDIDATES_FILE = _ingest_queue.INGEST_CANDIDATES_FILE


def ingest_worker_enabled() -> bool:
    return ingest_queue_enabled() and ingest_queue_mode() == "worker"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _max_batches() -> int:
    return max(1, int(os.getenv("HERMES_DIGEST_INGEST_MAX_BATCHES", "200").strip() or "200"))


def _batch_size() -> int:
    return max(1, int(os.getenv("HERMES_DIGEST_INGEST_BATCH", "64").strip() or "64"))


def queue_row_to_rss_item(row: dict[str, Any]) -> dict[str, Any] | None:
    """Нормализует строку очереди в RSS-like item для build_candidates_from_items."""
    import collect_sources as cs

    item = row.get("item") if isinstance(row.get("item"), dict) else {}
    link = cs.normalize_text(item.get("link", ""))
    if not link:
        return None
    title = cs.normalize_text(item.get("title", ""))
    body = cs.normalize_text(item.get("body") or item.get("summary") or "")
    feed = cs.normalize_text(item.get("source_feed") or row.get("source_id") or row.get("source_kind") or "")
    return {
        "title": title,
        "link": link,
        "body": body,
        "published_at": item.get("published_at"),
        "feed": feed,
        "source_kind": row.get("source_kind"),
        "source_id": row.get("source_id"),
        "ingest_enqueued_at_utc": row.get("enqueued_at_utc"),
    }


def dedupe_rss_items(
    new_items: list[dict[str, Any]],
    existing_items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Дедуп по link относительно уже принятых в этом прогоне воркера."""
    import collect_sources as cs

    seen_existing = {cs.normalize_text(i.get("link", "")).lower() for i in existing_items if i.get("link")}
    unique_new: list[dict[str, Any]] = []
    for it in new_items:
        link = cs.normalize_text(it.get("link", "")).lower()
        if not link or link in seen_existing:
            continue
        seen_existing.add(link)
        unique_new.append(it)
    skipped = max(0, len(new_items) - len(unique_new))
    return unique_new, skipped


def merge_candidates_dedup(
    base: list[dict[str, Any]],
    extra: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Дедуп кандидатов по candidate_id."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for cand in list(base) + list(extra):
        cid = str(cand.get("candidate_id") or "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(cand)
    return out


def append_staging_records(records: list[dict[str, Any]]) -> None:
    path = _ingest_queue.INGEST_STAGING_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def append_candidate_records(candidates: list[dict[str, Any]], *, claim_id: str | None) -> None:
    path = _ingest_queue.INGEST_CANDIDATES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for cand in candidates:
            row = {
                "staged_at_utc": _utc_now(),
                "claim_id": claim_id,
                "candidate_id": cand.get("candidate_id"),
                "title": cand.get("title"),
                "source_url": cand.get("source_url"),
                "hybrid_decision_prefilter": cand.get("hybrid_decision_prefilter"),
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _reset_worker_artifacts() -> None:
    """Очищает staging/candidates в начале прогона cron."""
    for path in (_ingest_queue.INGEST_STAGING_FILE, _ingest_queue.INGEST_CANDIDATES_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")


_CRON_SAFE_WORKER_KEYS = frozenset(
    {
        "enabled",
        "mode",
        "phase",
        "batches",
        "claimed_total",
        "normalized_total",
        "dedup_skipped",
        "failed_batches",
        "candidates_total",
        "pending_left",
        "staging_path",
        "candidates_path",
        "note",
        "queue_stats_before",
        "queue_stats_after",
        "queue_stats_after_worker",
        "enqueue_error",
        "worker_error",
        "error",
    }
)


def _sanitize_json_value(value: Any) -> Any:
    """Рекурсивно приводит значения к JSON-safe типам для cron stdout."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(v) for v in value]
    if isinstance(value, set):
        return [_sanitize_json_value(v) for v in value]
    return value


def summarize_worker_result(result: dict[str, Any]) -> dict[str, Any]:
    """Метрики воркера для cron payload без candidates и datetime."""
    if not isinstance(result, dict):
        return {}
    out: dict[str, Any] = {}
    for key in _CRON_SAFE_WORKER_KEYS:
        if key in result:
            out[key] = _sanitize_json_value(result[key])
    if "filter_metrics" in result and isinstance(result["filter_metrics"], dict):
        out["filter_metrics"] = _sanitize_json_value(result["filter_metrics"])
    return out


def _merge_filter_metrics(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, val in extra.items():
        if isinstance(val, (int, float)) and isinstance(out.get(key), (int, float)):
            out[key] = int(out[key]) + int(val)
        else:
            out[key] = val
    return out


def run_ingest_worker_pass(run_profile: dict[str, Any]) -> dict[str, Any]:
    """Обрабатывает всю pending-очередь батчами до normalize → candidates (без финального evidence)."""
    import collect_sources as cs

    if not ingest_worker_enabled():
        stats = queue_stats()
        return {
            "enabled": False,
            "mode": ingest_queue_mode(),
            "candidates": [],
            "filter_metrics": {},
            "pending_left": stats.get("pending", 0),
        }

    _reset_worker_artifacts()
    all_candidates: list[dict[str, Any]] = []
    filter_metrics: dict[str, Any] = {}
    seen_rss: list[dict[str, Any]] = []
    batches = 0
    claimed_total = 0
    normalized_total = 0
    dedup_skipped = 0
    failed_batches = 0

    while batches < _max_batches():
        claim = claim_pending_batch(max_items=_batch_size())
        rows = claim.get("rows") or []
        if not rows:
            break
        claim_id = claim.get("claim_id")
        batches += 1
        try:
            raw_items = [queue_row_to_rss_item(r) for r in rows]
            raw_items = [i for i in raw_items if i]
            unique_items, skipped = dedupe_rss_items(raw_items, seen_rss)
            dedup_skipped += skipped
            seen_rss.extend(unique_items)
            normalized_total += len(unique_items)
            claimed_total += len(rows)

            staging_rows = [
                {
                    "staged_at_utc": _utc_now(),
                    "claim_id": claim_id,
                    "source_kind": it.get("source_kind"),
                    "link": it.get("link"),
                    "title": it.get("title"),
                }
                for it in unique_items
            ]
            append_staging_records(staging_rows)

            batch_candidates, batch_metrics = cs.build_candidates_from_items(unique_items, run_profile)
            all_candidates = merge_candidates_dedup(all_candidates, batch_candidates)
            append_candidate_records(batch_candidates, claim_id=claim_id)
            filter_metrics = _merge_filter_metrics(filter_metrics, batch_metrics)
            finalize_claim(claim_id, rows, outcome="processed")
        except Exception as exc:  # noqa: BLE001
            failed_batches += 1
            finalize_claim(claim_id, rows, outcome="failed", error=str(exc))
            raise

    stats = queue_stats()
    return {
        "enabled": True,
        "mode": "worker",
        "phase": "candidates_ready",
        "batches": batches,
        "claimed_total": claimed_total,
        "normalized_total": normalized_total,
        "dedup_skipped": dedup_skipped,
        "failed_batches": failed_batches,
        "candidates_total": len(all_candidates),
        "candidates": all_candidates,
        "filter_metrics": filter_metrics,
        "pending_left": stats.get("pending", 0),
        "staging_path": str(_ingest_queue.INGEST_STAGING_FILE),
        "candidates_path": str(_ingest_queue.INGEST_CANDIDATES_FILE),
        "note": (
            "Vector, hybrid, LLM и evidence_table — в build_evidence_table_from_candidates "
            "после объединения с кандидатами из collect."
        ),
    }
