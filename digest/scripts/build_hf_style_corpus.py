#!/usr/bin/env python3
"""Offline: build style_reference corpus from HuggingFace TASS (filtered leads)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERMES_HOME = Path(__file__).resolve().parents[2]
CORPUS_ROOT = HERMES_HOME / "digest" / "quality_corpus"
REFERENCE_DIR = CORPUS_ROOT / "reference" / "tass"
MANIFEST_PATH = CORPUS_ROOT / "manifest.yaml"

TASS_RUBRICS = ("armiya-i-opk", "politika", "mezhdunarodnaya-panorama")
COVID_RE = re.compile(
    r"коронавирус|ковид|covid|омикрон|вакцин|qr-код|qr код",
    re.I,
)
URL_RUBRIC_RE = re.compile(r"tass\.ru/([^/]+)/")


def _normalize_lead(text: str) -> str:
    text = " ".join((text or "").split()).strip()
    if not text:
        return ""
    try:
        from digest_content_quality import normalize_publication_lexicon  # noqa: WPS433

        text = normalize_publication_lexicon(text)
    except ImportError:
        pass
    try:
        from digest_rules_registry import apply_terminology_replacements  # noqa: WPS433

        text = apply_terminology_replacements(text)
    except ImportError:
        pass
    return text


def _filter_row(url: str, title: str, lead: str) -> bool:
    m = URL_RUBRIC_RE.search(url or "")
    if not m or m.group(1) not in TASS_RUBRICS:
        return False
    blob = f"{title} {lead}"
    if COVID_RE.search(blob):
        return False
    n = len(lead or "")
    return 40 <= n <= 280


def _iter_tass_rows(parquet_path: Path | None, max_rows: int):
    if parquet_path and parquet_path.is_file():
        import pyarrow.parquet as pq

        table = pq.read_table(str(parquet_path), columns=["url", "title", "lead"])
        for i in range(table.num_rows):
            yield {
                "url": table["url"][i].as_py(),
                "title": table["title"][i].as_py(),
                "lead": table["lead"][i].as_py(),
            }
            if i + 1 >= max_rows:
                break
        return
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError("Install datasets or pass --parquet PATH") from exc
    ds = load_dataset("DinaYatsuk/TASS", split="train", streaming=True)
    for i, row in enumerate(ds):
        yield row
        if i + 1 >= max_rows:
            break


def _load_manifest_entries() -> list[dict[str, Any]]:
    if not MANIFEST_PATH.is_file():
        return []
    import yaml

    doc = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = doc.get("entries") if isinstance(doc, dict) else []
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _write_manifest(entries: list[dict[str, Any]]) -> None:
    import yaml

    doc = {
        "version": 1,
        "description": "Эталоны и антипримеры качества военно-политической сводки",
        "entries": entries,
    }
    MANIFEST_PATH.write_text(
        yaml.safe_dump(doc, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def build_corpus(
    *,
    max_items: int = 400,
    parquet_path: Path | None = None,
    dry_run: bool = False,
    scan_limit: int = 25000,
) -> dict[str, Any]:
    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    entries = _load_manifest_entries()
    existing_ids = {str(e.get("id")) for e in entries}
    added: list[dict[str, Any]] = []
    seen_hash: set[str] = set()

    for row in _iter_tass_rows(parquet_path, scan_limit):
        url = str(row.get("url") or "")
        title = str(row.get("title") or "")
        lead = str(row.get("lead") or "")
        if not _filter_row(url, title, lead):
            continue
        norm = _normalize_lead(lead)
        if not norm:
            continue
        h = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
        if h in seen_hash:
            continue
        seen_hash.add(h)
        entry_id = f"style_ref_tass_{h}"
        if entry_id in existing_ids:
            continue
        rel = f"reference/tass/{entry_id}.txt"
        if not dry_run:
            (CORPUS_ROOT / rel).write_text(norm + "\n", encoding="utf-8")
        entries.append(
            {
                "id": entry_id,
                "path": rel,
                "region_id": "global",
                "quality": "style_reference",
                "tags": ["tass_lead", "formal_agency", "hf_tass"],
            }
        )
        existing_ids.add(entry_id)
        added.append({"id": entry_id, "url": url})
        if len(added) >= max_items:
            break

    if not dry_run and added:
        _write_manifest(entries)

    return {"added": len(added), "ids": [a["id"] for a in added[:5]], "dry_run": dry_run}


def main() -> int:
    if str(HERMES_HOME / "digest" / "scripts") not in sys.path:
        sys.path.insert(0, str(HERMES_HOME / "digest" / "scripts"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max", type=int, default=400)
    parser.add_argument("--parquet", type=Path, default=None)
    parser.add_argument("--scan-limit", type=int, default=25000)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = build_corpus(
        max_items=args.max,
        parquet_path=args.parquet,
        dry_run=args.dry_run,
        scan_limit=args.scan_limit,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
