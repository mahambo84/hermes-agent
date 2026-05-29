#!/usr/bin/env python3
"""Offline RAG threshold calibration for gold/bad/style_reference."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERMES_HOME = Path(__file__).resolve().parents[2]
RUNTIME = HERMES_HOME / "digest" / "runtime"


def _score_pair(query: str, entry: dict[str, Any]) -> float:
    from digest_quality_index import _cosine, _embed_text, _jaccard, _token_set  # noqa: WPS433

    text = str(entry.get("text") or "")
    q_tokens = _token_set(query)
    score = _jaccard(q_tokens, _token_set(text))
    q_emb = _embed_text(query)
    emb = entry.get("embedding")
    if q_emb and isinstance(emb, list):
        score = max(score, _cosine(q_emb, emb))
    return score


def calibrate(blocks_path: Path | None) -> dict[str, Any]:
    from digest_quality_index import load_corpus_entries, load_index  # noqa: WPS433

    load_index()
    entries = load_corpus_entries()
    by_q: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        q = str(e.get("quality") or "")
        by_q.setdefault(q, []).append(e)

    samples: list[str] = []
    if blocks_path and blocks_path.is_file():
        data = json.loads(blocks_path.read_text(encoding="utf-8"))
        for block in data.get("blocks") or []:
            if isinstance(block, dict):
                t = str(block.get("digest_text") or "").strip()
                if len(t) > 100:
                    samples.append(t)

    gold_scores: list[float] = []
    bad_scores: list[float] = []
    style_scores: list[float] = []

    for sample in samples[:20]:
        for e in by_q.get("gold", [])[:30]:
            gold_scores.append(_score_pair(sample, e))
        for e in by_q.get("bad", [])[:30]:
            bad_scores.append(_score_pair(sample, e))
        for e in by_q.get("style_reference", [])[:50]:
            style_scores.append(_score_pair(sample, e))

    def pct(vals: list[float], p: float, default: float) -> float:
        if not vals:
            return default
        s = sorted(vals)
        idx = int(len(s) * p)
        return round(s[min(idx, len(s) - 1)], 3)

    rec = {
        "DIGEST_QUALITY_MIN_GOLD_SIM": str(pct(gold_scores, 0.1, 0.12)),
        "DIGEST_QUALITY_MAX_BAD_SIM": str(pct(bad_scores, 0.9, 0.55)),
        "DIGEST_QUALITY_MIN_STYLE_REF_SIM": str(pct(style_scores, 0.1, 0.05)),
    }
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sample_blocks": len(samples),
        "gold_scores_n": len(gold_scores),
        "bad_scores_n": len(bad_scores),
        "style_scores_n": len(style_scores),
        "recommended_env": rec,
    }


def main() -> int:
    if str(HERMES_HOME / "digest" / "scripts") not in sys.path:
        sys.path.insert(0, str(HERMES_HOME / "digest" / "scripts"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=Path, default=RUNTIME / "digest_blocks_latest.json")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    report = calibrate(args.blocks if args.blocks.is_file() else None)
    out = args.output or RUNTIME / f"rag_calibration_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"-> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
