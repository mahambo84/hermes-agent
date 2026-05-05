#!/usr/bin/env python3
"""Миграция fallback-векторов из JSON в DuckDB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from vector_store import VectorStore


def _load_fallback(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"fallback file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, dict):
        raise ValueError("fallback payload must be object")
    return payload


def _table_count(db_path: Path, table: str) -> int:
    import duckdb  # type: ignore

    con = duckdb.connect(str(db_path))
    try:
        row = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0]) if row else 0
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate digest vector fallback JSON to DuckDB.")
    parser.add_argument(
        "--fallback",
        default="/home/maksim/.hermes/digest/runtime/parquet/vector_store_fallback.json",
        help="Path to vector_store_fallback.json",
    )
    parser.add_argument(
        "--db",
        default="/home/maksim/.hermes/digest/runtime/vector_index.duckdb",
        help="Target DuckDB path",
    )
    parser.add_argument(
        "--parquet-dir",
        default="/home/maksim/.hermes/digest/runtime/parquet",
        help="Parquet export directory",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow migration even when target DB already has rows.",
    )
    args = parser.parse_args()

    fallback_path = Path(args.fallback)
    db_path = Path(args.db)
    parquet_dir = Path(args.parquet_dir)

    payload = _load_fallback(fallback_path)
    events = payload.get("events") or []
    vectors = payload.get("vectors") or []
    neighbors = payload.get("neighbors") or {}
    embedding_model = str(payload.get("embedding_model") or "unknown")
    embedding_version = str(payload.get("embedding_version") or "v1")

    if not isinstance(events, list) or not isinstance(vectors, list) or not isinstance(neighbors, dict):
        raise ValueError("fallback payload has invalid structure")
    if len(events) != len(vectors):
        raise ValueError(f"events/vectors mismatch: {len(events)} != {len(vectors)}")

    store = VectorStore(db_path=db_path, parquet_dir=parquet_dir)
    if store._duckdb is None:  # noqa: SLF001
        raise RuntimeError("duckdb is unavailable, migration cannot proceed")

    existing_embeddings = _table_count(db_path, "embeddings")
    if existing_embeddings > 0 and not args.force:
        raise RuntimeError(
            "target duckdb already contains embeddings; rerun with --force if you really need duplicate import"
        )

    result = store.upsert_batch(
        events=events,
        vectors=vectors,
        embedding_model=embedding_model,
        embedding_version=embedding_version,
        neighbors=neighbors,
    )

    summary = {
        "ok": bool(result.get("ok")),
        "store_mode": result.get("mode"),
        "events_in_payload": len(events),
        "vectors_in_payload": len(vectors),
        "neighbors_keys": len(neighbors),
        "db_path": str(db_path),
        "events_rows": _table_count(db_path, "events"),
        "embeddings_rows": _table_count(db_path, "embeddings"),
        "links_rows": _table_count(db_path, "links"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
