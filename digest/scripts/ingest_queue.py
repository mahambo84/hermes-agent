#!/usr/bin/env python3
"""Файловая очередь сырых элементов источников.

Режимы (HERMES_DIGEST_INGEST_QUEUE_MODE):
- ``audit`` (по умолчанию): только запись в ingest_queue.jsonl для аудита и будущего воркера.
  Не подмешивает данные в evidence_table и не заменяет collect → hybrid → llm_selection.
- ``worker``: зарезервирован; полная поэтапная обработка каждого сообщения до evidence — отдельный этап.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
INGEST_QUEUE_FILE = RUNTIME_DIR / "ingest_queue.jsonl"
INGEST_STATE_FILE = RUNTIME_DIR / "ingest_queue_state.json"
INGEST_STAGING_FILE = RUNTIME_DIR / "ingest_staging_latest.jsonl"


def ingest_queue_enabled() -> bool:
    return os.getenv("HERMES_DIGEST_INGEST_QUEUE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def ingest_queue_mode() -> str:
    """audit | worker (worker — не реализован, только заглушка)."""
    return (os.getenv("HERMES_DIGEST_INGEST_QUEUE_MODE", "audit") or "audit").strip().lower()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_state() -> dict[str, Any]:
    if not INGEST_STATE_FILE.is_file():
        return {"processed_ids": [], "last_drain_at_utc": None}
    try:
        return json.loads(INGEST_STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"processed_ids": [], "last_drain_at_utc": None}


def _write_state(state: dict[str, Any]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    INGEST_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def enqueue_items(source_kind: str, source_id: str, items: list[dict[str, Any]]) -> int:
    """Добавляет элементы в очередь; возвращает число новых записей."""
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


def drain_pending_batch(max_items: int = 64) -> dict[str, Any]:
    """В режиме audit — только метрики очереди; в worker — будущая обработка в staging/evidence."""
    mode = ingest_queue_mode()
    if mode != "worker":
        stats = queue_stats()
        return {
            "enabled": ingest_queue_enabled(),
            "mode": mode,
            "phase": "audit_only",
            "note": (
                "Полная поэтапная обработка сообщений до evidence не выполняется. "
                "Конвейер: collect_sources → build_evidence_table → orchestrator."
            ),
            "drained": 0,
            "pending_left": stats.get("pending", 0),
            "queued_total": stats.get("total", 0),
            "queue_path": stats.get("path", str(INGEST_QUEUE_FILE)),
        }
    if not INGEST_QUEUE_FILE.is_file():
        return {"enabled": ingest_queue_enabled(), "mode": "worker", "drained": 0, "pending_left": 0}
    lines = INGEST_QUEUE_FILE.read_text(encoding="utf-8").splitlines()
    state = _read_state()
    processed_ids: set[str] = set(state.get("processed_ids") or [])
    pending_rows: list[dict[str, Any]] = []
    other_rows: list[str] = []
    for idx, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            other_rows.append(line)
            continue
        key = f"{idx}:{row.get('enqueued_at_utc')}:{row.get('source_id')}"
        if row.get("status") == "pending" and key not in processed_ids:
            pending_rows.append((key, row))
        else:
            other_rows.append(line)

    drained = 0
    still_pending: list[str] = []
    for key, row in pending_rows:
        if drained >= max_items:
            row["status"] = "pending"
            still_pending.append(json.dumps(row, ensure_ascii=False))
            continue
        row["status"] = "processed"
        row["processed_at_utc"] = _utc_now()
        other_rows.append(json.dumps(row, ensure_ascii=False))
        processed_ids.add(key)
        drained += 1

    INGEST_QUEUE_FILE.write_text("\n".join(other_rows + still_pending) + ("\n" if other_rows or still_pending else ""), encoding="utf-8")
    state["processed_ids"] = list(processed_ids)[-5000:]
    state["last_drain_at_utc"] = _utc_now()
    _write_state(state)
    pending_left = sum(1 for line in INGEST_QUEUE_FILE.read_text(encoding="utf-8").splitlines() if '"pending"' in line)
    return {
        "enabled": True,
        "mode": "worker",
        "drained": drained,
        "pending_left": pending_left,
        "queue_path": str(INGEST_QUEUE_FILE),
        "staging_path": str(INGEST_STAGING_FILE),
    }


def queue_stats() -> dict[str, Any]:
    if not INGEST_QUEUE_FILE.is_file():
        return {"path": str(INGEST_QUEUE_FILE), "total": 0, "pending": 0}
    pending = processed = 0
    for line in INGEST_QUEUE_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        if '"pending"' in line:
            pending += 1
        elif '"processed"' in line:
            processed += 1
    return {"path": str(INGEST_QUEUE_FILE), "total": pending + processed, "pending": pending, "processed": processed}
