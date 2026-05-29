#!/usr/bin/env python3
"""Draft bad corpus entries from diagnostics/gate alerts (dry-run by default)."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(__file__).resolve().parents[2]
CORPUS_ROOT = HERMES_HOME / "digest" / "quality_corpus"
RUNTIME = HERMES_HOME / "digest" / "runtime"


def _slug(s: str, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", s.lower())[:n].strip("_")
    return s or "snippet"


def mine_from_blocks(blocks_path: Path, *, dry_run: bool = True) -> list[dict]:
    if not blocks_path.is_file():
        return []
    data = json.loads(blocks_path.read_text(encoding="utf-8"))
    drafts: list[dict] = []
    for alert in data.get("rag_alerts") or []:
        if not isinstance(alert, str) or "matches_bad_corpus" not in alert:
            continue
        drafts.append({"source": "rag_alert", "hint": alert})
    for block in data.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        text = str(block.get("digest_text") or "").strip()
        if "Событие связано с" in text:
            drafts.append(
                {
                    "source": "forbid_prose",
                    "region_id": str(block.get("id") or "global"),
                    "text": text[:500],
                }
            )
    if dry_run:
        return drafts
    bad_dir = CORPUS_ROOT / "bad" / "global"
    bad_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d")
    written: list[dict] = []
    for i, d in enumerate(drafts[:10]):
        if "text" not in d:
            continue
        name = f"auto_{ts}_{_slug(d.get('source', 'x'))}_{i}.txt"
        path = bad_dir / name
        path.write_text(d["text"] + "\n", encoding="utf-8")
        written.append({"path": str(path.relative_to(CORPUS_ROOT)), "id": f"bad_{name[:-4]}"})
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=Path, default=RUNTIME / "digest_blocks_latest.json")
    parser.add_argument("--apply", action="store_true", help="Write draft files (default dry-run)")
    args = parser.parse_args()
    out = mine_from_blocks(args.blocks, dry_run=not args.apply)
    print(json.dumps({"count": len(out), "items": out}, ensure_ascii=False, indent=2))
    if not args.apply:
        print("dry-run: use --apply to write files, then add manifest entries manually", file=__import__("sys").stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
