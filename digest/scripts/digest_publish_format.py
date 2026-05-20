#!/usr/bin/env python3
"""Post-process Military Digest cron delivery: strip meta, renumber [N], sources block."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


def get_hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))


DIGEST_HEADER = "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"
CITE_RE = re.compile(r"\[(\d+)\]")
META_LINE_PATTERNS = (
    re.compile(r"^\s*Теперь сформирую\b", re.I),
    re.compile(r"^\s*Based on\b", re.I),
    re.compile(r"^\s*Let me\b", re.I),
    re.compile(r"^\s*I'll\b", re.I),
    re.compile(r"^\s*I will\b", re.I),
    re.compile(r"^\s*Сейчас (?:я )?(?:прочитаю|сформирую|соберу)\b", re.I),
)
MIN_THESIS_MATCH_TOKENS = 2
MIN_BODY_ROW_OVERLAP = 2


def strip_meta_preamble(text: str) -> str:
    """Remove planning lines before the digest header."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    header_seen = False
    for line in lines:
        if not header_seen:
            if DIGEST_HEADER in line:
                header_seen = True
                out.append(line)
                continue
            if any(p.search(line) for p in META_LINE_PATTERNS):
                continue
            if line.strip().startswith("**") and "СВОДКА" in line:
                header_seen = True
                out.append(DIGEST_HEADER)
                continue
            continue
        out.append(line)
    joined = "\n".join(out).strip()
    if DIGEST_HEADER not in joined and "СВОДКА" in (text or ""):
        idx = (text or "").find("ВОЕННО")
        if idx >= 0:
            joined = (text or "")[idx:].strip()
    return joined


def _token_set(text: str) -> set[str]:
    low = (text or "").lower()
    tokens = re.findall(r"[а-яёa-z]{4,}", low)
    return set(tokens)


def _primary_citation_url(item: dict[str, Any]) -> str:
    cites = item.get("citations") or []
    if isinstance(cites, list) and cites:
        first = cites[0]
        if isinstance(first, dict):
            return str(first.get("source_url") or "").strip()
    return ""


def load_assessment_rows(hermes_home: Path | None = None) -> list[dict[str, Any]]:
    """One row per news_assessment: thesis + primary URL (orchestrator contract)."""
    root = hermes_home or get_hermes_home()
    path = root / "digest" / "runtime" / "news_assessments_latest.json"
    rows: list[dict[str, Any]] = []
    if not path.is_file():
        return rows
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return rows
    for item in data.get("news_assessments") or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("pipeline_meta") if isinstance(item.get("pipeline_meta"), dict) else {}
        if meta.get("strict_rejected"):
            continue
        thesis = str(item.get("thesis") or "").strip()
        url = _primary_citation_url(item)
        if not thesis or not url:
            continue
        rows.append(
            {
                "news_id": str(item.get("news_id") or ""),
                "thesis": thesis,
                "url": url,
                "tokens": _token_set(thesis),
                "significance": int(item.get("significance_1_10", 0) or 0),
            }
        )
    return rows


def load_assembled_event_order(hermes_home: Path | None = None) -> list[str]:
    """Optional digestAssembler order for tie-breaking."""
    root = hermes_home or get_hermes_home()
    path = root / "digest" / "runtime" / "digest_assembled_latest.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    used = data.get("events_used") or []
    if not isinstance(used, list):
        return []
    return [str(x) for x in used if x]


def _rows_relevant_to_digest(body: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    body_tokens = _token_set(body)
    if not body_tokens:
        return rows
    relevant: list[dict[str, Any]] = []
    for row in rows:
        overlap = len(body_tokens & row["tokens"])
        if overlap >= MIN_BODY_ROW_OVERLAP:
            relevant.append(row)
    return relevant or rows


def _score_thesis_for_context(context: str, row: dict[str, Any]) -> float:
    ctx = _token_set(context)
    ev = row.get("tokens") or set()
    if not ctx or not ev:
        return 0.0
    overlap = len(ctx & ev)
    if overlap < MIN_THESIS_MATCH_TOKENS:
        return 0.0
    return overlap / max(1, len(ev))


def _pick_row_for_context(
    context: str,
    rows: list[dict[str, Any]],
    used_news_ids: set[str],
    assembled_order: list[str],
) -> dict[str, Any] | None:
    candidates = [r for r in rows if r["news_id"] not in used_news_ids]
    if not candidates:
        candidates = list(rows)
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for row in candidates:
        score = _score_thesis_for_context(context, row)
        order_bonus = 0
        if row["news_id"] in assembled_order:
            order_bonus = len(assembled_order) - assembled_order.index(row["news_id"])
        scored.append((score, order_bonus, row))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    best_score = scored[0][0] if scored else 0.0
    if best_score > 0:
        return scored[0][2]
    if assembled_order:
        for nid in assembled_order:
            if nid in used_news_ids:
                continue
            for row in candidates:
                if row["news_id"] == nid:
                    return row
    for row in candidates:
        if row["news_id"] not in used_news_ids:
            return row
    return candidates[0] if candidates else None


def load_url_catalog(
    hermes_home: Path | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible catalog from assessment rows."""
    rows = load_assessment_rows(hermes_home)
    return [
        {"url": r["url"], "label": r["thesis"][:120], "event": {"title": r["thesis"], "news_id": r["news_id"]}}
        for r in rows
    ]


def renumber_citations_and_build_sources(
    text: str,
    catalog: list[dict[str, Any]] | None = None,
    *,
    hermes_home: Path | None = None,
    assessment_rows: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """
    Renumber [N] to 1..K in order of appearance; map each cite to news_assessment thesis match.
    """
    rows = assessment_rows if assessment_rows is not None else load_assessment_rows(hermes_home)
    if catalog and not rows:
        rows = [
            {
                "news_id": str(c.get("event", {}).get("news_id") or ""),
                "thesis": str(c.get("label") or ""),
                "url": str(c.get("url") or ""),
                "tokens": _token_set(str(c.get("label") or "")),
                "significance": 0,
            }
            for c in catalog
            if c.get("url")
        ]
    if not rows:
        return text, ""

    body_for_filter = CITE_RE.sub("", text)
    rows = _rows_relevant_to_digest(body_for_filter, rows)
    assembled_order = load_assembled_event_order(hermes_home)

    parts = CITE_RE.split(text)
    if len(parts) < 2:
        return text, ""

    new_urls: dict[int, str] = {}
    next_idx = 0
    out_chunks: list[str] = [parts[0]]
    used_news_ids: set[str] = set()

    for i in range(1, len(parts), 2):
        tail = parts[i + 1] if i + 1 < len(parts) else ""
        context = out_chunks[-1][-500:]
        row = _pick_row_for_context(context, rows, used_news_ids, assembled_order)
        if not row:
            continue
        next_idx += 1
        new_urls[next_idx] = row["url"]
        used_news_ids.add(row["news_id"])
        out_chunks.append(f"[{next_idx}]")
        out_chunks.append(tail)

    body = "".join(out_chunks)
    lines = ["ИСТОЧНИКИ:"]
    for n in sorted(new_urls.keys()):
        lines.append(f"[{n}] {new_urls[n]}")
    sources_block = "\n".join(lines)
    return body, sources_block


def split_editorial_notes(text: str) -> tuple[str, str]:
    """Separate [EDITORIAL_NOTES] block from main body."""
    marker = "[EDITORIAL_NOTES]"
    if marker not in text:
        return text.rstrip("-\n ").strip(), ""
    head, _, notes = text.partition(marker)
    head = re.sub(r"\n-{3,}\s*\n-{3,}\s*", "\n\n---\n\n", head)
    head = re.sub(r"\n-{3,}\s*$", "", head.strip())
    return head.strip(), marker + notes


def format_military_digest_delivery(
    raw_text: str,
    *,
    hermes_home: Path | None = None,
    attach_sources_to_body: bool = False,
) -> tuple[str, str | None]:
    """
    Full post-process for Telegram/email.
    Returns (digest_message, optional_second_message_with_sources_only).
    """
    text = strip_meta_preamble(raw_text or "")
    body, notes = split_editorial_notes(text)
    body, sources = renumber_citations_and_build_sources(body, hermes_home=hermes_home)
    if notes:
        body = f"{body}\n\n---\n\n{notes}"
    if attach_sources_to_body:
        return f"{body}\n\n{sources}".strip(), None
    if sources.strip():
        return body.strip(), sources.strip()
    return body.strip(), None


def format_digest_for_cron_response(raw_text: str) -> str:
    """Single-string fallback (body only, sources appended if short)."""
    body, sources = format_military_digest_delivery(raw_text, attach_sources_to_body=False)
    if not sources:
        return body
    return body
