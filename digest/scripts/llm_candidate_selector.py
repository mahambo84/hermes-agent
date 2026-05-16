#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LLM-отбор кандидатов для digest через delegate_task.

Вход:
  --input  JSON-файл {"candidates":[...]}
Выход:
  stdout JSON {"status":"ok|degraded","decisions":[...],"error":"..."}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_candidates(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("candidates") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for row in items:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "candidate_id": str(row.get("candidate_id") or ""),
                "title": str(row.get("title") or "")[:500],
                "body": str(row.get("body") or "")[:1600],
                "source_url": str(row.get("source_url") or "")[:500],
                "source_feed": str(row.get("source_feed") or "")[:500],
                "published_at": str(row.get("published_at") or "")[:120],
                "source_role": str(row.get("source_role") or "primary")[:80],
            }
        )
    return out


def _parse_json_from_summary(summary: str | None) -> dict:
    if not summary:
        return {}
    text = summary.strip()
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def _normalize_decisions(rows: list[dict], candidate_ids: set[str]) -> list[dict]:
    out: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cid = str(row.get("candidate_id") or "").strip()
        if not cid or cid not in candidate_ids:
            continue
        label = str(row.get("relevance_label") or "").strip().lower()
        if label not in {"include", "exclude", "needs_review"}:
            label = "needs_review"
        try:
            score = float(row.get("relevance_score", 0.0) or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        score = max(0.0, min(1.0, score))
        try:
            confidence = float(row.get("confidence", 0.0) or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))
        tags = row.get("topic_tags")
        if not isinstance(tags, list):
            tags = []
        tags = [str(t)[:60] for t in tags[:8] if str(t).strip()]
        out.append(
            {
                "candidate_id": cid,
                "relevance_label": label,
                "relevance_score": round(score, 3),
                "confidence": round(confidence, 3),
                "topic_tags": tags,
                "reason_short": str(row.get("reason_short") or "")[:240],
            }
        )
    return out


def select_candidates(candidates: list[dict], *, topic_query: str | None = None, keywords: list[str] | None = None) -> dict:
    if not candidates:
        return {"status": "ok", "decisions": []}
    from digest_hermes_delegation import get_parent_agent
    from tools.delegate_tool import delegate_task

    if topic_query:
        prompt_path = Path(__file__).resolve().parent.parent / "prompts/topic_event_filter_prompt.txt"
        tpl = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else ""
        kw_str = ", ".join(keywords or [])
        context = (
            tpl.format(
                topic_query=topic_query[:500],
                keywords=kw_str[:400],
                candidates_json=json.dumps({"candidates": candidates}, ensure_ascii=False)[:12000],
            )
            if tpl
            else (
                f"Отбери кандидатов по теме: {topic_query}. "
                f"Кандидаты:\n{json.dumps({'candidates': candidates}, ensure_ascii=False)[:12000]}"
            )
        )
        goal = "Классифицируй кандидатов по теме запроса. Верни одну строку JSON с payload.decisions."
    else:
        goal = (
            "Ты selectionAgent. Классифицируй кандидатов в военно-политический дайджест по актуальной повестке. "
            "Верни строго одну строку JSON: "
            '{"payload":{"decisions":[{"candidate_id":"...","relevance_label":"include|exclude|needs_review",'
            '"relevance_score":0.0,"confidence":0.0,"topic_tags":[],"reason_short":"..."}]}}'
        )
        context = (
            "Правила: учитывай полный текст title+body, новизну и релевантность военно-политической повестке. "
            "Не отбрасывай важные события из-за нестандартного заголовка. "
            f"Кандидаты JSON:\n{json.dumps({'candidates': candidates}, ensure_ascii=False)}"
        )
        goal = goal
    parent = get_parent_agent()
    if topic_query:
        raw = delegate_task(goal=goal, context=context, toolsets=["file"], role="leaf", parent_agent=parent)
    else:
        raw = delegate_task(goal=goal, context=context, toolsets=["file"], role="leaf", parent_agent=parent)
    data = json.loads(raw) if isinstance(raw, str) else {}
    if data.get("error"):
        return {"status": "degraded", "decisions": [], "error": str(data.get("error"))}
    results = data.get("results") or []
    if not results:
        return {"status": "degraded", "decisions": [], "error": "empty_results"}
    summary = results[0].get("summary") or ""
    parsed = _parse_json_from_summary(summary)
    payload = parsed.get("payload") if isinstance(parsed, dict) else {}
    rows = payload.get("decisions") if isinstance(payload, dict) else []
    decisions = _normalize_decisions(rows if isinstance(rows, list) else [], {str(c.get("candidate_id") or "") for c in candidates})
    if not decisions:
        return {"status": "degraded", "decisions": [], "error": "empty_decisions"}
    return {"status": "ok", "decisions": decisions}


def select_candidates_for_topic(
    candidates: list[dict],
    *,
    topic_query: str,
    keywords: list[str] | None = None,
) -> dict:
    """Публичный API для topic_event_filter."""
    return select_candidates(candidates, topic_query=topic_query, keywords=keywords)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Путь к JSON с candidates")
    parser.add_argument("--topic-query", default=None, help="Тематический запрос для topic-brief")
    parser.add_argument("--keywords", default="", help="Ключевые слова через запятую")
    args = parser.parse_args()
    try:
        candidates = _load_candidates(Path(args.input))
        extra_kw = [k.strip() for k in (args.keywords or "").split(",") if k.strip()]
        if args.topic_query:
            result = select_candidates(candidates, topic_query=args.topic_query, keywords=extra_kw)
        else:
            result = select_candidates(candidates)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("status") == "ok" else 2
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "degraded", "decisions": [], "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
