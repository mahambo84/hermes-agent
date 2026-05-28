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
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
HERMES_ROOT = SCRIPTS_DIR.parent.parent
HERMES_AGENT_ROOT = HERMES_ROOT / "hermes-agent"
RUNTIME_DIR = HERMES_ROOT / "digest" / "runtime"
DIAGNOSTICS_FILE = RUNTIME_DIR / "llm_selection_diagnostics_latest.json"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _ensure_delegate_path() -> None:
    """Hermes delegate_task lives under hermes-agent/tools."""
    ha = str(HERMES_AGENT_ROOT.resolve())
    if ha not in sys.path:
        sys.path.insert(0, ha)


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


def _retry_on_empty_enabled() -> bool:
    raw = os.getenv("HERMES_LLM_SELECTION_RETRY_ON_EMPTY", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _fallback_needs_review_decisions(candidates: list[dict], *, reason: str) -> list[dict]:
    """Rescue batch when delegate returns empty JSON — hybrid gate can still include items."""
    out: list[dict] = []
    for row in candidates:
        cid = str(row.get("candidate_id") or "").strip()
        if not cid:
            continue
        out.append(
            {
                "candidate_id": cid,
                "relevance_label": "needs_review",
                "relevance_score": 0.55,
                "confidence": 0.4,
                "topic_tags": [],
                "reason_short": reason[:240],
            }
        )
    return out


def _write_diagnostics(record: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    record.setdefault("generated_at_utc", datetime.now(timezone.utc).isoformat())
    DIAGNOSTICS_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def _summary_preview(summary: str, limit: int = 400) -> str:
    text = (summary or "").replace("\n", " ").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def _invoke_selection(
    candidates: list[dict],
    *,
    topic_query: str | None,
    keywords: list[str] | None,
    strict_json: bool,
) -> dict:
    _ensure_delegate_path()
    from digest_hermes_delegation import get_parent_agent
    from digest_delegate_parse import extract_decisions_payload, parse_json_from_summary
    from tools.delegate_tool import delegate_task

    strict_hint = (
        " Верни ТОЛЬКО одну строку JSON без markdown и пояснений."
        if strict_json
        else ""
    )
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
        goal = (
            "Классифицируй кандидатов по теме запроса. "
            "Верни одну строку JSON с payload.decisions."
            + strict_hint
        )
    else:
        goal = (
            "Ты selectionAgent. Классифицируй кандидатов в военно-политический дайджест по актуальной повестке. "
            "Верни строго одну строку JSON: "
            '{"payload":{"decisions":[{"candidate_id":"...","relevance_label":"include|exclude|needs_review",'
            '"relevance_score":0.0,"confidence":0.0,"topic_tags":[],"reason_short":"..."}]}}'
            + strict_hint
        )
        context = (
            "Правила: учитывай полный текст title+body, новизну и релевантность военно-политической повестке. "
            "Не отбрасывай важные события из-за нестандартного заголовка. "
            f"Кандидаты JSON:\n{json.dumps({'candidates': candidates}, ensure_ascii=False)}"
        )
    parent = get_parent_agent()
    raw = delegate_task(goal=goal, context=context, toolsets=["file"], role="leaf", parent_agent=parent)
    data = json.loads(raw) if isinstance(raw, str) else {}
    if data.get("error"):
        return {"status": "degraded", "decisions": [], "error": str(data.get("error")), "summary_preview": ""}
    results = data.get("results") or []
    if not results:
        return {"status": "degraded", "decisions": [], "error": "empty_results", "summary_preview": ""}
    summary = results[0].get("summary") or ""
    parsed = parse_json_from_summary(summary)
    payload = extract_decisions_payload(parsed)
    rows = payload.get("decisions") if isinstance(payload, dict) else []
    decisions = _normalize_decisions(
        rows if isinstance(rows, list) else [],
        {str(c.get("candidate_id") or "") for c in candidates},
    )
    if not decisions:
        return {
            "status": "degraded",
            "decisions": [],
            "error": "empty_decisions",
            "summary_preview": _summary_preview(summary),
        }
    return {"status": "ok", "decisions": decisions, "summary_preview": _summary_preview(summary)}


def select_candidates(
    candidates: list[dict],
    *,
    topic_query: str | None = None,
    keywords: list[str] | None = None,
) -> dict:
    if not candidates:
        return {"status": "ok", "decisions": []}
    result = _invoke_selection(
        candidates,
        topic_query=topic_query,
        keywords=keywords,
        strict_json=False,
    )
    if result.get("status") == "ok":
        _write_diagnostics(
            {
                "status": "ok",
                "candidate_count": len(candidates),
                "decision_count": len(result.get("decisions") or []),
                "retry_used": False,
            }
        )
        return result
    if result.get("error") == "empty_decisions" and _retry_on_empty_enabled():
        retry_candidates = candidates[:1] if len(candidates) == 1 else candidates[: max(1, len(candidates) // 2)]
        retry = _invoke_selection(
            retry_candidates,
            topic_query=topic_query,
            keywords=keywords,
            strict_json=True,
        )
        if retry.get("status") != "ok" and len(candidates) == 1:
            retry = _invoke_selection(
                candidates,
                topic_query=topic_query,
                keywords=keywords,
                strict_json=True,
            )
        _write_diagnostics(
            {
                "status": retry.get("status"),
                "candidate_count": len(candidates),
                "retry_candidate_count": len(retry_candidates),
                "decision_count": len(retry.get("decisions") or []),
                "retry_used": True,
                "first_error": result.get("error"),
                "summary_preview": retry.get("summary_preview") or result.get("summary_preview"),
            }
        )
        if retry.get("status") == "ok":
            return retry
        fallback = _fallback_needs_review_decisions(candidates, reason="empty_decisions_hybrid_rescue")
        if fallback:
            _write_diagnostics(
                {
                    "status": "ok",
                    "candidate_count": len(candidates),
                    "decision_count": len(fallback),
                    "retry_used": True,
                    "rescue": "needs_review_fallback",
                    "first_error": result.get("error"),
                }
            )
            return {"status": "ok", "decisions": fallback, "rescue": "needs_review_fallback"}
    _write_diagnostics(
        {
            "status": result.get("status"),
            "candidate_count": len(candidates),
            "decision_count": 0,
            "retry_used": False,
            "error": result.get("error"),
            "summary_preview": result.get("summary_preview"),
        }
    )
    return result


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
