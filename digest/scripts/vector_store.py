#!/usr/bin/env python3
"""DuckDB/Parquet хранилище векторных артефактов."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class VectorStore:
    def __init__(self, db_path: Path, parquet_dir: Path) -> None:
        self.db_path = db_path
        self.parquet_dir = parquet_dir
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self._duckdb = None
        self._ensure_db()

    def _ensure_db(self) -> None:
        try:
            import duckdb  # type: ignore
        except Exception:
            self._duckdb = None
            return
        self._duckdb = duckdb.connect(str(self.db_path))
        self._duckdb.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
              event_id VARCHAR,
              title VARCHAR,
              published_at VARCHAR,
              source_url VARCHAR,
              created_at VARCHAR
            );
            """
        )
        self._duckdb.execute(
            """
            CREATE TABLE IF NOT EXISTS embeddings (
              event_id VARCHAR,
              embedding_model VARCHAR,
              embedding_dim INTEGER,
              embedding_version VARCHAR,
              vector_json VARCHAR,
              created_at VARCHAR
            );
            """
        )
        self._duckdb.execute(
            """
            CREATE TABLE IF NOT EXISTS links (
              event_id VARCHAR,
              neighbor_event_id VARCHAR,
              similarity DOUBLE,
              created_at VARCHAR
            );
            """
        )

    def upsert_batch(
        self,
        events: list[dict[str, Any]],
        vectors: list[list[float]],
        embedding_model: str,
        embedding_version: str,
        neighbors: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        if self._duckdb is None:
            dump = {
                "generated_at_utc": ts,
                "embedding_model": embedding_model,
                "embedding_version": embedding_version,
                "events": events,
                "vectors": vectors,
                "neighbors": neighbors,
            }
            (self.parquet_dir / "vector_store_fallback.json").write_text(
                json.dumps(dump, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            return {"ok": False, "mode": "json_fallback"}

        for idx, event in enumerate(events):
            eid = event.get("event_id")
            self._duckdb.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                [eid, event.get("title"), event.get("published_at"), event.get("source_url"), ts],
            )
            vec = vectors[idx] if idx < len(vectors) else []
            self._duckdb.execute(
                "INSERT INTO embeddings VALUES (?, ?, ?, ?, ?, ?)",
                [eid, embedding_model, len(vec), embedding_version, json.dumps(vec), ts],
            )
            for nb in neighbors.get(eid, []):
                self._duckdb.execute(
                    "INSERT INTO links VALUES (?, ?, ?, ?)",
                    [eid, nb.get("event_id"), float(nb.get("similarity", 0.0)), ts],
                )
        self._duckdb.execute(
            f"COPY events TO '{str(self.parquet_dir / 'events_latest.parquet')}' (FORMAT PARQUET)"
        )
        self._duckdb.execute(
            f"COPY embeddings TO '{str(self.parquet_dir / 'embeddings_latest.parquet')}' (FORMAT PARQUET)"
        )
        self._duckdb.execute(
            f"COPY links TO '{str(self.parquet_dir / 'links_latest.parquet')}' (FORMAT PARQUET)"
        )
        return {"ok": True, "mode": "duckdb"}

    def query_historical_neighbors(
        self,
        event_ids: list[str],
        vectors: list[list[float]],
        *,
        embedding_model: str,
        window_hours: int = 48,
        top_k: int = 5,
        min_similarity: float = 0.86,
        max_historical_rows: int = 8000,
    ) -> dict[str, list[dict[str, Any]]]:
        """kNN по прошлым прогонам для кросс-выпускного дедупа."""
        out: dict[str, list[dict[str, Any]]] = {eid: [] for eid in event_ids}
        if self._duckdb is None or not vectors:
            return out
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, window_hours))).isoformat()
        try:
            rows = self._duckdb.execute(
                """
                SELECT event_id, vector_json
                FROM embeddings
                WHERE embedding_model = ?
                  AND created_at >= ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                [embedding_model, cutoff, max_historical_rows],
            ).fetchall()
        except Exception:  # noqa: BLE001
            return out
        historical: list[tuple[str, list[float]]] = []
        current_ids = set(event_ids)
        for row in rows:
            hid = str(row[0] or "")
            if hid in current_ids:
                continue
            try:
                vec = json.loads(row[1] or "[]")
            except Exception:  # noqa: BLE001
                continue
            if isinstance(vec, list) and vec:
                historical.append((hid, vec))
        if not historical:
            return out
        for idx, eid in enumerate(event_ids):
            vec = vectors[idx] if idx < len(vectors) else []
            if not vec:
                continue
            scored: list[dict[str, Any]] = []
            for hid, hvec in historical:
                sim = _cosine_similarity(vec, hvec)
                if sim >= min_similarity:
                    scored.append({"event_id": hid, "similarity": round(sim, 4), "historical": True})
            scored.sort(key=lambda x: float(x.get("similarity", 0.0)), reverse=True)
            out[eid] = scored[:top_k]
        return out
