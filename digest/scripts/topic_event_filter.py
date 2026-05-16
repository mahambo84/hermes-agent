#!/usr/bin/env python3
"""
topic_event_filter.py — отбор событий evidence по теме запроса.

* Keyword prefilter по title/body/feed.
* Опционально LLM через llm_candidate_selector (--topic-query).
* Пишет filtered_evidence.json и список event_ids.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
DEFAULT_EVIDENCE = RUNTIME_DIR / "evidence_table_latest.json"
PROMPT_FILE = DIGEST_ROOT / "prompts/topic_event_filter_prompt.txt"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _keywords(topic: str, extra: list[str] | None = None) -> list[str]:
    words = [w for w in re.split(r"\W+", _normalize(topic)) if len(w) > 2]
    if extra:
        words.extend(w for w in extra if len(w) > 2)
    seen: set[str] = set()
    out: list[str] = []
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out[:24]


def _keyword_score(event: dict, keywords: list[str]) -> float:
    if not keywords:
        return 0.0
    blob = _normalize(
        " ".join(
            [
                str(event.get("title") or ""),
                str(event.get("body") or event.get("summary") or ""),
                str(event.get("source_feed") or ""),
            ]
        )
    )
    hits = sum(blob.count(kw) for kw in keywords)
    return float(hits) / max(len(keywords), 1)


def _event_text_blob(event: dict) -> str:
    return " ".join(
        [
            str(event.get("title") or ""),
            str(event.get("body") or event.get("summary") or ""),
        ]
    ).strip()


def _to_candidate(event: dict) -> dict:
    eid = str(event.get("event_id") or "")
    return {
        "candidate_id": eid,
        "title": str(event.get("title") or "")[:500],
        "body": _event_text_blob(event)[:1600],
        "source_url": str(event.get("source_url") or "")[:500],
        "source_feed": str(event.get("source_feed") or "")[:500],
        "published_at": str(event.get("published_at") or "")[:120],
        "source_role": str(event.get("source_role") or "primary")[:80],
    }


def prefilter_events(
    events: list[dict],
    keywords: list[str],
    *,
    min_score: float = 0.15,
    keep_top_if_empty: int = 12,
) -> tuple[list[dict], list[dict]]:
    """Возвращает (passed, review_pool) после keyword prefilter."""
    if not events:
        return [], []
    scored: list[tuple[float, dict]] = []
    for ev in events:
        scored.append((_keyword_score(ev, keywords), ev))
    scored.sort(key=lambda x: x[0], reverse=True)
    passed = [ev for sc, ev in scored if sc >= min_score]
    if not passed and keep_top_if_empty > 0:
        passed = [ev for _, ev in scored[:keep_top_if_empty]]
    review = [ev for sc, ev in scored if ev not in passed and sc > 0]
    return passed, review


def apply_llm_filter(
    candidates: list[dict],
    topic_query: str,
    keywords: list[str],
    *,
    min_relevance: float = 0.55,
    use_llm: bool = True,
) -> dict[str, dict]:
    """candidate_id -> decision row."""
    decisions_map: dict[str, dict] = {}
    if not candidates or not use_llm:
        return decisions_map
    try:
        from llm_candidate_selector import select_candidates_for_topic

        result = select_candidates_for_topic(candidates, topic_query=topic_query, keywords=keywords)
        if result.get("status") != "ok":
            return decisions_map
        for row in result.get("decisions") or []:
            cid = str(row.get("candidate_id") or "")
            if cid:
                decisions_map[cid] = row
    except Exception:  # noqa: BLE001
        return decisions_map
    return decisions_map


def filter_events(
    evidence: dict[str, Any],
    *,
    topic_query: str,
    keywords: list[str] | None = None,
    min_relevance: float = 0.55,
    use_llm: bool = True,
) -> dict[str, Any]:
    events = list(evidence.get("events") or [])
    kws = keywords if keywords is not None else _keywords(topic_query)
    passed, review_pool = prefilter_events(events, kws)
    pool = passed + review_pool
    candidates = [_to_candidate(ev) for ev in pool]
    decisions_map = apply_llm_filter(
        candidates,
        topic_query,
        kws,
        min_relevance=min_relevance,
        use_llm=use_llm and os.environ.get("HERMES_TOPIC_FILTER_SKIP_LLM", "").strip() not in ("1", "true"),
    )

    filtered: list[dict] = []
    for ev in pool:
        eid = str(ev.get("event_id") or "")
        dec = decisions_map.get(eid)
        if dec:
            label = str(dec.get("relevance_label") or "").lower()
            score = float(dec.get("relevance_score") or 0.0)
            if label == "exclude":
                continue
            if label == "include" or (label == "needs_review" and score >= min_relevance * 0.85):
                ev = dict(ev)
                ev["topic_filter"] = dec
                filtered.append(ev)
            continue
        # * Fallback без LLM: keyword prefilter only
        if ev in passed:
            filtered.append(ev)

    if not filtered and passed:
        filtered = passed[: min(20, len(passed))]

    out = dict(evidence)
    out["events"] = filtered
    out["events_total"] = len(filtered)
    out["topic_filter_meta"] = {
        "topic_query": topic_query,
        "keywords": kws,
        "input_events": len(events),
        "prefilter_passed": len(passed),
        "llm_decisions": len(decisions_map),
        "min_relevance": min_relevance,
    }
    out["event_ids"] = [str(e.get("event_id")) for e in filtered if e.get("event_id")]
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True, help="Тема / событие")
    parser.add_argument("--input", default=str(DEFAULT_EVIDENCE), help="evidence_table JSON")
    parser.add_argument("--output", required=True, help="filtered_evidence.json")
    parser.add_argument("--min-relevance", type=float, default=0.55)
    parser.add_argument("--no-llm", action="store_true", help="Только keyword prefilter")
    parser.add_argument("--keywords", default="", help="Доп. ключевые слова через запятую")
    args = parser.parse_args()

    extra_kw = [k.strip() for k in args.keywords.split(",") if k.strip()]
    evidence = json.loads(Path(args.input).read_text(encoding="utf-8"))
    filtered = filter_events(
        evidence,
        topic_query=args.topic,
        keywords=_keywords(args.topic, extra_kw),
        min_relevance=args.min_relevance,
        use_llm=not args.no_llm,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "output": str(out_path),
                "events_total": filtered.get("events_total", 0),
                "event_ids": filtered.get("event_ids", []),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
