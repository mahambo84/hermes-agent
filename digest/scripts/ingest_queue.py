#!/usr/bin/env python3
"""Файловая очередь сырых элементов источников.

Режимы (HERMES_DIGEST_INGEST_QUEUE_MODE):
- ``audit``: только запись в ingest_queue.jsonl.
- ``worker``: claim → normalize/dedup/staging → кандидаты (см. ingest_worker.py).
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
INGEST_QUEUE_FILE = RUNTIME_DIR / "ingest_queue.jsonl"
INGEST_STATE_FILE = RUNTIME_DIR / "ingest_queue_state.json"
INGEST_STAGING_FILE = RUNTIME_DIR / "ingest_staging_latest.jsonl"
INGEST_CANDIDATES_FILE = RUNTIME_DIR / "ingest_candidates_latest.jsonl"


def ingest_queue_enabled() -> bool:
    return os.getenv("HERMES_DIGEST_INGEST_QUEUE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def ingest_queue_mode() -> str:
    return (os.getenv("HERMES_DIGEST_INGEST_QUEUE_MODE", "audit") or "audit").strip().lower()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_state() -> dict[str, Any]:
    if not INGEST_STATE_FILE.is_file():
        return {"processed_ids": [], "last_drain_at_utc": None, "claims": {}}
    try:
        return json.loads(INGEST_STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"processed_ids": [], "last_drain_at_utc": None, "claims": {}}


def _write_state(state: dict[str, Any]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    INGEST_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _row_key(idx: int, row: dict[str, Any]) -> str:
    return f"{idx}:{row.get('enqueued_at_utc')}:{row.get('source_id')}"


def _load_queue_lines() -> list[tuple[int, str, dict[str, Any] | None]]:
    if not INGEST_QUEUE_FILE.is_file():
        return []
    out: list[tuple[int, str, dict[str, Any] | None]] = []
    for idx, line in enumerate(INGEST_QUEUE_FILE.read_text(encoding="utf-8").splitlines()):
        raw = line.strip()
        if not raw:
            continue
        try:
            out.append((idx, raw, json.loads(raw)))
        except json.JSONDecodeError:
            out.append((idx, raw, None))
    return out


def _rewrite_queue(entries: list[str]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    body = "\n".join(entries)
    if body:
        body += "\n"
    INGEST_QUEUE_FILE.write_text(body, encoding="utf-8")


def enqueue_items(source_kind: str, source_id: str, items: list[dict[str, Any]]) -> int:
    if not ingest_queue_enabled() or not items:
        return 0
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    written = 0
    with INGEST_QUEUE_FILE.open("a", encoding="utf-8") as f:
        for item in items:
            if not isinstance(item, dict):
                continue
            row = {
                "enqueued_at_utc": _utc_now(),
                "status": "pending",
                "source_kind": source_kind,
                "source_id": source_id,
                "item": {
                    "title": item.get("title"),
                    "link": item.get("link"),
                    "published_at": item.get("published_at"),
                    "source_feed": item.get("source_feed") or item.get("feed"),
                    "body": (item.get("body") or item.get("summary") or "")[:4000],
                },
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    return written


def enqueue_snapshot(source_kind: str, snapshot: dict[str, Any]) -> int:
    if not isinstance(snapshot, dict):
        return 0
    total = 0
    for row in snapshot.get("per_source", []) or []:
        sid = str(row.get("source_id") or "")
        for item in row.get("items", []) or []:
            total += enqueue_items(source_kind, sid, [item])
    for item in snapshot.get("items", []) or []:
        total += enqueue_items(source_kind, str(snapshot.get("source_id") or source_kind), [item])
    return total


def claim_pending_batch(max_items: int = 64) -> dict[str, Any]:
    """Забирает до max_items pending; помечает их processing с claim_id."""
    if ingest_queue_mode() != "worker":
        stats = queue_stats()
        return {
            "mode": ingest_queue_mode(),
            "phase": "audit_only",
            "claim_id": None,
            "rows": [],
            "claimed": 0,
            "pending_left": stats.get("pending", 0),
        }
    if not INGEST_QUEUE_FILE.is_file():
        return {"mode": "worker", "claim_id": None, "rows": [], "claimed": 0, "pending_left": 0}

    state = _read_state()
    processed_ids: set[str] = set(state.get("processed_ids") or [])
    claim_id = str(uuid.uuid4())
    claimed_rows: list[dict[str, Any]] = []
    out_lines: list[str] = []
    claimed = 0

    for idx, raw, row in _load_queue_lines():
        if row is None:
            out_lines.append(raw)
            continue
        key = _row_key(idx, row)
        if claimed < max_items and row.get("status") == "pending" and key not in processed_ids:
            row = dict(row)
            row["status"] = "processing"
            row["claim_id"] = claim_id
            row["claimed_at_utc"] = _utc_now()
            row["_queue_key"] = key
            claimed_rows.append(row)
            out_lines.append(json.dumps(row, ensure_ascii=False))
            claimed += 1
            continue
        out_lines.append(json.dumps(row, ensure_ascii=False) if isinstance(row, dict) else raw)

    if claimed:
        _rewrite_queue(out_lines)
        claims = state.get("claims") or {}
        claims[claim_id] = {"claimed_at_utc": _utc_now(), "count": claimed}
        state["claims"] = claims
        _write_state(state)

    stats = queue_stats()
    return {
        "mode": "worker",
        "claim_id": claim_id,
        "rows": claimed_rows,
        "claimed": claimed,
        "pending_left": stats.get("pending", 0),
        "queue_path": str(INGEST_QUEUE_FILE),
    }


def finalize_claim(
    claim_id: str | None,
    rows: list[dict[str, Any]],
    *,
    outcome: str = "processed",
    error: str | None = None,
) -> None:
    """Завершает claim: pending/processing → processed|failed."""
    if not claim_id or not INGEST_QUEUE_FILE.is_file():
        return
    keys = {str(r.get("_queue_key") or "") for r in rows if r.get("_queue_key")}
    state = _read_state()
    processed_ids: set[str] = set(state.get("processed_ids") or [])
    out_lines: list[str] = []
    for idx, raw, row in _load_queue_lines():
        if row is None:
            out_lines.append(raw)
            continue
        key = _row_key(idx, row)
        if row.get("claim_id") == claim_id and key in keys:
            row = dict(row)
            row["status"] = outcome if outcome in {"processed", "failed"} else "processed"
            row["processed_at_utc"] = _utc_now()
            if error:
                row["error"] = error[:500]
            row.pop("claim_id", None)
            processed_ids.add(key)
            out_lines.append(json.dumps(row, ensure_ascii=False))
            continue
        out_lines.append(json.dumps(row, ensure_ascii=False))

    _rewrite_queue(out_lines)
    state["processed_ids"] = list(processed_ids)[-5000:]
    state["last_drain_at_utc"] = _utc_now()
    claims = state.get("claims") or {}
    claims.pop(str(claim_id), None)
    state["claims"] = claims
    _write_state(state)


def drain_pending_batch(max_items: int = 64) -> dict[str, Any]:
    """Совместимость: audit — метрики; worker — только статистика (обработка в ingest_worker)."""
    del max_items  # * claim выполняет ingest_worker.run_ingest_worker_pass
    mode = ingest_queue_mode()
    stats = queue_stats()
    if mode != "worker":
        return {
            "enabled": ingest_queue_enabled(),
            "mode": mode,
            "phase": "audit_only",
            "note": (
                "Полная обработка до evidence: HERMES_DIGEST_INGEST_QUEUE_MODE=worker "
                "и ingest_worker.run_ingest_worker_pass после enqueue."
            ),
            "drained": 0,
            "pending_left": stats.get("pending", 0),
            "queued_total": stats.get("total", 0),
            "queue_path": stats.get("path", str(INGEST_QUEUE_FILE)),
        }
    return {
        "enabled": True,
        "mode": "worker",
        "phase": "ingest_worker",
        "drained": 0,
        "pending_left": stats.get("pending", 0),
        "processing": stats.get("processing", 0),
        "queue_path": str(INGEST_QUEUE_FILE),
        "staging_path": str(INGEST_STAGING_FILE),
        "candidates_path": str(INGEST_CANDIDATES_FILE),
    }


def queue_stats() -> dict[str, Any]:
    if not INGEST_QUEUE_FILE.is_file():
        return {"path": str(INGEST_QUEUE_FILE), "total": 0, "pending": 0, "processing": 0}
    pending = processing = processed = failed = 0
    for _idx, _raw, row in _load_queue_lines():
        if not isinstance(row, dict):
            continue
        st = str(row.get("status") or "")
        if st == "pending":
            pending += 1
        elif st == "processing":
            processing += 1
        elif st == "failed":
            failed += 1
        elif st == "processed":
            processed += 1
    total = pending + processing + processed + failed
    return {
        "path": str(INGEST_QUEUE_FILE),
        "total": total,
        "pending": pending,
        "processing": processing,
        "processed": processed,
        "failed": failed,
    }
