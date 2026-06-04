#!/usr/bin/env python3
"""Post-process Military Digest cron delivery: strip meta, remove inline [N], sources block."""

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
MIN_SOURCE_PARAGRAPH_OVERLAP = 2
MIN_SOURCE_COVERAGE_RATIO = 0.5
CONTEXT_CHARS_BEFORE_CITE = 900
_SELF_PROMO_URL_RE = re.compile(r"t\.me/TumanMir|/TumanMir/", re.I)
# * Weak tokens that appear in many theses and break fuzzy matching.
def _truthy_env(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def sources_strict_enabled() -> bool:
    return _truthy_env("DIGEST_SOURCES_STRICT", "1")


def sources_strict_resolve_base_enabled() -> bool:
    return _truthy_env("DIGEST_SOURCES_STRICT_RESOLVE_BASE", "1")


GENERIC_MATCH_TOKENS = frozenset(
    {
        "trump",
        "russia",
        "china",
        "ukraine",
        "israel",
        "iran",
        "states",
        "united",
        "president",
        "minister",
        "official",
        "military",
        "security",
        "international",
        "conflict",
        "war",
        "visit",
        "meeting",
        "leaders",
        "countries",
        "region",
        "global",
        "cooperation",
        "strategic",
        "partnership",
        "administration",
        "government",
        "defence",
        "defense",
        "forces",
        "continues",
        "including",
        "according",
        "statement",
        "reported",
        "sources",
    }
)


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


def _token_set(text: str, *, drop_generic: bool = True) -> set[str]:
    low = (text or "").lower()
    tokens = set(re.findall(r"[а-яёa-z]{4,}", low))
    if drop_generic:
        specific = tokens - GENERIC_MATCH_TOKENS
        return specific if len(specific) >= 2 else tokens
    return tokens


def _strip_existing_sources_block(text: str) -> str:
    """Remove trailing ИСТОЧНИКИ block so publish can rebuild URLs."""
    marker = "ИСТОЧНИКИ:"
    if marker not in text:
        return text
    head, _, _tail = text.partition(marker)
    return head.rstrip()


def _latest_pipeline_run_dir(runtime: Path) -> Path | None:
    pipe = runtime / "pipeline"
    if not pipe.is_dir():
        return None
    candidates: list[tuple[float, Path]] = []
    for run_dir in pipe.iterdir():
        if not run_dir.is_dir():
            continue
        manifest_path = run_dir / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not manifest.get("finished_at_utc"):
            continue
        candidates.append((manifest_path.stat().st_mtime, run_dir))
    if not candidates:
        return None
    candidates.sort(key=lambda t: t[0], reverse=True)
    return candidates[0][1]


def _is_self_promo_url(url: str) -> bool:
    return bool(_SELF_PROMO_URL_RE.search(str(url or "")))


def _filter_self_promo_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if not _is_self_promo_url(str(row.get("url") or ""))]


def _assessment_row_from_item(
    news_id: str,
    item: dict[str, Any],
    *,
    event_url: str = "",
) -> dict[str, Any] | None:
    thesis = str(item.get("thesis") or item.get("title") or "").strip()
    url = _primary_citation_url(item) or str(event_url or item.get("source_url") or "").strip()
    if not url:
        return None
    if not thesis:
        thesis = url[:120]
    return {
        "news_id": str(item.get("news_id") or news_id),
        "thesis": thesis,
        "url": url,
        "tokens": _token_set(thesis),
        "significance": int(item.get("significance_1_10", 0) or 0),
    }


def _load_pipeline_item(
    run_dir: Path,
    event_id: str,
) -> dict[str, Any] | None:
    final_path = run_dir / "items" / str(event_id) / "final_assessment.json"
    if not final_path.is_file():
        return None
    try:
        item = json.loads(final_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(item, dict):
        return None
    event_url = ""
    event_in = run_dir / "items" / str(event_id) / "event_in.json"
    if event_in.is_file():
        try:
            ev = json.loads(event_in.read_text(encoding="utf-8"))
            event_url = str(ev.get("source_url") or "").strip()
        except (json.JSONDecodeError, OSError):
            pass
    return _assessment_row_from_item(str(event_id), item, event_url=event_url)


def resolve_source_rows_for_order(
    order: list[str],
    rows: list[dict[str, Any]] | None = None,
    *,
    hermes_home: Path | None = None,
) -> list[dict[str, Any]]:
    """
    Resolve citation URLs for events_used order (exact id, then base pipeline id).
    Never adds unrelated rows — strict list only.
    """
    from digest_content_quality import assessment_base_id  # noqa: WPS433

    root = hermes_home or get_hermes_home()
    if rows is None:
        catalog = load_assessment_rows(root)
        pipeline = load_pipeline_assessment_rows(root)
        by_id: dict[str, dict[str, Any]] = {}
        for row in catalog + pipeline:
            nid = str(row.get("news_id") or "")
            if nid:
                by_id[nid] = row
        rows = list(by_id.values())

    by_id = {str(r.get("news_id") or ""): r for r in rows if r.get("news_id")}
    run_dir = _latest_pipeline_run_dir(root / "digest" / "runtime")
    ordered: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for nid in order:
        nid = str(nid).strip()
        if not nid:
            continue
        row = by_id.get(nid)
        if not row and sources_strict_resolve_base_enabled():
            base = assessment_base_id(nid)
            if base and base != nid:
                row = by_id.get(base)
                if not row and run_dir is not None:
                    loaded = _load_pipeline_item(run_dir, base)
                    if loaded:
                        row = loaded
                        by_id[base] = loaded
        if not row and run_dir is not None:
            base = assessment_base_id(nid)
            loaded = _load_pipeline_item(run_dir, base or nid)
            if loaded:
                row = loaded
        if not row:
            continue
        url = str(row.get("url") or "").strip()
        if not url or url in seen_urls or _is_self_promo_url(url):
            continue
        ordered.append(
            {
                "news_id": nid,
                "thesis": str(row.get("thesis") or ""),
                "url": url,
                "tokens": row.get("tokens") or _token_set(str(row.get("thesis") or "")),
                "significance": int(row.get("significance") or 0),
            }
        )
        seen_urls.add(url)
    return ordered


def load_pipeline_assessment_rows(hermes_home: Path | None = None) -> list[dict[str, Any]]:
    """Rows from latest finished orchestrator run (thesis + URL per event_id)."""
    root = hermes_home or get_hermes_home()
    run_dir = _latest_pipeline_run_dir(root / "digest" / "runtime")
    if run_dir is None:
        return []
    try:
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    event_ids = manifest.get("event_ids") or []
    rows: list[dict[str, Any]] = []
    for event_id in event_ids:
        if not event_id:
            continue
        final_path = run_dir / "items" / str(event_id) / "final_assessment.json"
        if not final_path.is_file():
            continue
        try:
            item = json.loads(final_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(item, dict):
            continue
        thesis = str(item.get("thesis") or "").strip()
        url = _primary_citation_url(item)
        if not thesis or not url:
            event_in = run_dir / "items" / str(event_id) / "event_in.json"
            if event_in.is_file():
                try:
                    ev = json.loads(event_in.read_text(encoding="utf-8"))
                    url = url or str(ev.get("source_url") or "").strip()
                    thesis = thesis or str(ev.get("title") or "").strip()
                except (json.JSONDecodeError, OSError):
                    pass
        if not thesis or not url:
            continue
        rows.append(
            {
                "news_id": str(item.get("news_id") or event_id),
                "thesis": thesis,
                "url": url,
                "tokens": _token_set(thesis),
                "significance": int(item.get("significance_1_10", 0) or 0),
            }
        )
    return _filter_self_promo_rows(rows)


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
    return _filter_self_promo_rows(rows)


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


def _context_before_cite(body_prefix: str) -> str:
    """Use regional block (e.g. «Азия:») or last paragraph so cite sees full facts."""
    chunk = (body_prefix or "")[-1500:]
    section = re.search(
        r"(?:\n\n|^)((?:Азия|Ближний Восток|Африка|Европа|Украина|Глобальные|Дипломатия|ЗАКЛЮЧЕНИЕ)"
        r"[^\n]*(?::[^\n]*)?[\s\S]*)$",
        chunk,
    )
    if section:
        return section.group(1)
    parts = chunk.split("\n\n")
    if len(parts) >= 2:
        return "\n\n".join(parts[-2:])
    return chunk[-CONTEXT_CHARS_BEFORE_CITE:]


def _score_thesis_for_context(context: str, row: dict[str, Any]) -> float:
    ctx = _token_set(context)
    ev = row.get("tokens") or set()
    if not ctx or not ev:
        return 0.0
    shared = ctx & ev
    overlap = len(shared)
    if overlap < MIN_THESIS_MATCH_TOKENS:
        return 0.0
    specificity = sum(1.2 for _ in shared)
    return specificity / max(1.0, len(ev) ** 0.5)


def _pick_row_for_context(
    context: str,
    rows: list[dict[str, Any]],
    used_news_ids: set[str],
    assembled_order: list[str],
) -> dict[str, Any] | None:
    candidates = list(rows)
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for row in candidates:
        score = _score_thesis_for_context(context, row)
        if row["news_id"] in used_news_ids:
            score *= 0.55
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


def strip_inline_citation_markers(text: str) -> str:
    """Remove [N] indexes from digest body; they are not shown to readers."""
    if not text:
        return ""
    out = CITE_RE.sub("", text)
    out = re.sub(r"[ \t]+\n", "\n", out)
    out = re.sub(r"  +", " ", out)
    out = re.sub(r" ([,.;:!?])", r"\1", out)
    return out.strip()


def _resolve_assessment_rows(
    catalog: list[dict[str, Any]] | None,
    *,
    hermes_home: Path | None = None,
    assessment_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if assessment_rows is not None:
        return _filter_self_promo_rows(assessment_rows)
    rows = load_pipeline_assessment_rows(hermes_home)
    if not rows:
        rows = load_assessment_rows(hermes_home)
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
    return rows


def _url_domain(url: str) -> str:
    low = (url or "").lower()
    if "://" in low:
        low = low.split("://", 1)[1]
    return low.split("/", 1)[0] if low else ""


def validate_block_sources_relevance(
    block_text: str,
    source_rows: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    """
    Check that numbered sources overlap block prose (per-paragraph coverage).
    Returns (ok, alerts).
    """
    import os

    if not source_rows:
        return True, []
    paragraphs = [p.strip() for p in (block_text or "").split("\n\n") if p.strip()]
    if not paragraphs:
        return True, []

    matched_paras: set[int] = set()
    irrelevant: list[str] = []
    for row in source_rows:
        url = str(row.get("url") or "").strip()
        row_tokens = row.get("tokens") or _token_set(str(row.get("thesis") or ""))
        best_overlap = 0
        best_idx = -1
        for idx, para in enumerate(paragraphs):
            overlap = len(_token_set(para) & row_tokens)
            if overlap > best_overlap:
                best_overlap = overlap
                best_idx = idx
        if best_overlap >= MIN_SOURCE_PARAGRAPH_OVERLAP and best_idx >= 0:
            matched_paras.add(best_idx)
        elif url:
            irrelevant.append(_url_domain(url) or url[:40])

    coverage = len(matched_paras) / max(1, len(paragraphs))
    min_ratio = MIN_SOURCE_COVERAGE_RATIO
    try:
        min_ratio = float(os.environ.get("DIGEST_SOURCES_MIN_COVERAGE", str(MIN_SOURCE_COVERAGE_RATIO)))
    except ValueError:
        pass
    alerts: list[str] = []
    for dom in irrelevant[:5]:
        if dom:
            alerts.append(f"source_irrelevant:{dom}")
    if coverage < min_ratio:
        alerts.append(f"sources_low_coverage:{coverage:.2f}")
    ok = coverage >= min_ratio and not irrelevant
    if os.environ.get("DIGEST_SOURCES_RELEVANCE_WARN_ONLY", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        ok = True
    return ok, alerts


def _order_rows_by_body_relevance(
    rows: list[dict[str, Any]],
    body: str,
) -> list[dict[str, Any]]:
    """Sort source rows by token overlap with full block body (best match first)."""
    if not body.strip() or not rows:
        return rows
    scored = [( _score_thesis_for_context(body, row), row) for row in rows]
    scored.sort(key=lambda t: t[0], reverse=True)
    return [row for score, row in scored if score > 0] or [row for _, row in scored]


def _order_rows_for_sources(
    rows: list[dict[str, Any]],
    assembled_order: list[str],
    *,
    body: str = "",
    strict_order_only: bool = False,
) -> list[dict[str, Any]]:
    """Order URL list by digestAssembler events_used, else significance, optional body filter."""
    if body.strip() and not assembled_order:
        rows = _rows_relevant_to_digest(body, rows)
    by_id = {r["news_id"]: r for r in rows if r.get("news_id")}
    ordered: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()

    strict_mode = sources_strict_enabled()

    for nid in assembled_order:
        row = by_id.get(nid)
        if not row and strict_mode and sources_strict_resolve_base_enabled():
            try:
                from digest_content_quality import assessment_base_id  # noqa: WPS433

                base = assessment_base_id(str(nid))
                if base:
                    row = by_id.get(base)
            except ImportError:
                pass
        if not row:
            continue
        url = str(row.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        ordered.append(row)
        seen_urls.add(url)
        seen_ids.add(nid)

    if strict_order_only:
        if strict_mode:
            return ordered
        if body.strip() and os.environ.get("DIGEST_SOURCES_RELEVANCE_ORDER", "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return _order_rows_by_body_relevance(ordered, body)
        return ordered

    if strict_mode and assembled_order:
        return ordered

    rest = sorted(
        [r for r in rows if r.get("news_id") not in seen_ids],
        key=lambda r: (-int(r.get("significance") or 0), str(r.get("news_id") or "")),
    )
    for row in rest:
        url = str(row.get("url") or "").strip()
        if url and url not in seen_urls:
            ordered.append(row)
            seen_urls.add(url)
    return ordered


def _source_line(idx: int, row: dict[str, Any]) -> str:
    url = str(row.get("url") or "").strip()
    note = ""
    low = url.lower()
    if "rybar_africa" in low or "rybar-africa" in low:
        note = " (канал Rybar — линия СВО, не континент Африка)"
    return f"[{idx}] {url}{note}"


def build_sources_block(
    *,
    hermes_home: Path | None = None,
    assessment_rows: list[dict[str, Any]] | None = None,
    catalog: list[dict[str, Any]] | None = None,
    body: str = "",
    events_used_order: list[str] | None = None,
    exclude_urls: set[str] | None = None,
) -> str:
    """
    Numbered ИСТОЧНИКИ block for a separate Telegram message (not counted in 10000-char body limit).
    Order follows events_used_order, else digest_assembled events_used when present.
    """
    rows = _resolve_assessment_rows(catalog, hermes_home=hermes_home, assessment_rows=assessment_rows)
    if not rows:
        return ""
    assembled_order = events_used_order if events_used_order else load_assembled_event_order(hermes_home)
    strict_only = bool(events_used_order)
    ordered = _order_rows_for_sources(
        rows,
        assembled_order,
        body=body,
        strict_order_only=strict_only,
    )
    if exclude_urls:
        ordered = [r for r in ordered if str(r.get("url") or "").strip() not in exclude_urls]
    if not ordered:
        return ""
    lines = ["ИСТОЧНИКИ:"]
    for idx, row in enumerate(ordered, start=1):
        lines.append(_source_line(idx, row))
    return "\n".join(lines)


def renumber_citations_and_build_sources(
    text: str,
    catalog: list[dict[str, Any]] | None = None,
    *,
    hermes_home: Path | None = None,
    assessment_rows: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """
    Strip inline [N] from body; build ИСТОЧНИКИ from pipeline assessments (not fuzzy-matched to prose).
    """
    body = strip_inline_citation_markers(text)
    sources = build_sources_block(
        hermes_home=hermes_home,
        assessment_rows=assessment_rows,
        catalog=catalog,
        body=body,
    )
    return body, sources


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
    body = _strip_existing_sources_block(body)
    body = strip_inline_citation_markers(body)
    sources = build_sources_block(hermes_home=hermes_home, body=body)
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


def load_blocks_artifact(hermes_home: Path | None = None) -> dict[str, Any]:
    root = hermes_home or get_hermes_home()
    path = root / "digest" / "runtime" / "digest_blocks_latest.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _is_template_rf_conclusion(text: str) -> bool:
    low = (text or "").lower()
    if "требует уточнения первичных источников" in low:
        return True
    if "сохраняется повышенная турбулентность" in low and "мониторинг первичных источников" in low:
        return True
    try:
        from digest_content_quality import is_legacy_rf_conclusion_template  # noqa: WPS433

        return is_legacy_rf_conclusion_template(text)
    except ImportError:
        return False


def _block_publishable(block: dict[str, Any]) -> bool:
    """Skip blocks that failed Russian language guard or lint blockers."""
    if block.get("language_ok") is False:
        return False
    if block.get("sources_ok") is False:
        return False
    text = strip_inline_citation_markers(str(block.get("digest_text") or "")).strip()
    if not text:
        return False
    if str(block.get("id") or "") == "rf_conclusion" or str(block.get("label") or "") == "ЗАКЛЮЧЕНИЕ":
        if _is_template_rf_conclusion(text):
            return False
    if os.environ.get("DIGEST_PUBLISH_LINT_BLOCK", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        try:
            from digest_text_linter import lint_block  # noqa: WPS433

            alerts = lint_block(block)
            hard_prefixes = (
                "delegate_failure:",
                "cross_region:",
                "self_promo:",
                "meta_phrase:",
            )
            if any(any(a.startswith(prefix) for prefix in hard_prefixes) for a in alerts):
                return False
        except ImportError:
            pass
        try:
            from digest_content_quality import is_delegate_failure_paragraph  # noqa: WPS433

            if is_delegate_failure_paragraph(text):
                return False
        except ImportError:
            pass
    return True


def _append_block_message(
    messages: list[tuple[str, str | None]],
    block: dict[str, Any],
    *,
    hermes_home: Path | None,
    rows: list[dict[str, Any]],
    heading_prefix: str | None = None,
    published_urls: set[str] | None = None,
    attach_sources: bool = True,
) -> None:
    if not _block_publishable(block):
        return
    label = str(block.get("label") or block.get("id") or "").strip()
    text = strip_inline_citation_markers(str(block.get("digest_text") or ""))
    if heading_prefix:
        body = f"{heading_prefix}:\n\n{text}".strip()
    elif label:
        body = f"{label}:\n\n{text}".strip()
    else:
        body = text.strip()
    if not body:
        return
    sources: str | None = None
    if attach_sources and block.get("sources_ok") is not False:
        used = block.get("events_used") or []
        order = [str(x) for x in used if x] if isinstance(used, list) else []
        exclude = published_urls if published_urls is not None else None
        bindings = block.get("paragraph_bindings")
        if isinstance(bindings, list) and bindings:
            block_rows = []
            for b in bindings:
                if not isinstance(b, dict):
                    continue
                url = str(b.get("source_url") or "").strip()
                nid = str(b.get("news_id") or "").strip()
                if url and nid:
                    block_rows.append(
                        {
                            "news_id": nid,
                            "url": url,
                            "thesis": str(b.get("thesis") or ""),
                            "tokens": _token_set(str(b.get("thesis") or "")),
                            "significance": 0,
                        }
                    )
            if not order:
                order = [str(b.get("news_id")) for b in bindings if isinstance(b, dict) and b.get("news_id")]
        elif sources_strict_enabled() and order:
            block_rows = resolve_source_rows_for_order(order, rows, hermes_home=hermes_home)
        else:
            block_rows = rows
            if order:
                order_set = set(order)
                block_rows = [r for r in rows if str(r.get("news_id") or "") in order_set]
            if os.environ.get("DIGEST_SOURCES_RELEVANCE_CHECK", "0").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            ) and not sources_strict_enabled():
                ok, _alerts = validate_block_sources_relevance(text, block_rows)
                if not ok:
                    relevant_rows: list[dict[str, Any]] = []
                    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
                    for row in block_rows:
                        row_tokens = row.get("tokens") or _token_set(str(row.get("thesis") or ""))
                        for para in paragraphs:
                            if len(_token_set(para) & row_tokens) >= MIN_SOURCE_PARAGRAPH_OVERLAP:
                                relevant_rows.append(row)
                                break
                    block_rows = relevant_rows
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        if sources_strict_enabled() and order and len(block_rows) < max(1, len(paragraphs)):
            block["sources_ok"] = False
            block_rows = block_rows or []
        sources = build_sources_block(
            hermes_home=hermes_home,
            assessment_rows=block_rows,
            events_used_order=order,
            exclude_urls=exclude,
        )
        if sources_strict_enabled() and order and not sources.strip():
            block["sources_ok"] = False
            sources = None
        if sources and sources.strip() and published_urls is not None:
            for line in sources.splitlines():
                if line.startswith("[") and "http" in line:
                    url = line.split("]", 1)[1].strip().split(" (", 1)[0].strip()
                    if url:
                        published_urls.add(url)
    messages.append((body, sources.strip() if sources else None))


def format_region_blocks_delivery(
    blocks_payload: dict[str, Any] | None = None,
    *,
    hermes_home: Path | None = None,
) -> list[tuple[str, str | None]]:
    """
    v2: запевка (шапка + вводная), регионы, хвосты, заключение — каждый с ИСТОЧНИКИ отдельно.
    """
    data = blocks_payload if blocks_payload is not None else load_blocks_artifact(hermes_home)
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return []

    header = data.get("header") if isinstance(data.get("header"), dict) else {}
    title = str(header.get("title") or DIGEST_HEADER).strip()
    header_line = str(header.get("header_line") or "").strip()
    if not header_line:
        as_of = str(header.get("as_of_msk") or header.get("date_msk") or "").strip()
        header_line = f"{title} {as_of}".strip() if as_of else title

    intro = data.get("intro_overture") if isinstance(data.get("intro_overture"), dict) else {}
    intro_text = ""
    if _block_publishable(intro):
        intro_text = strip_inline_citation_markers(str(intro.get("digest_text") or "")).strip()

    opener_parts = [header_line]
    if intro_text:
        opener_parts.append("")
        opener_parts.append(intro_text)
    messages: list[tuple[str, str | None]] = []
    published_urls: set[str] = set()

    rows = load_pipeline_assessment_rows(hermes_home)
    if not rows:
        rows = load_assessment_rows(hermes_home)

    messages.append(("\n".join(opener_parts), None))

    blocks = data.get("blocks") or []
    if isinstance(blocks, list):
        for block in blocks:
            if isinstance(block, dict):
                _append_block_message(
                    messages,
                    block,
                    hermes_home=hermes_home,
                    rows=rows,
                    published_urls=published_urls,
                )

    tails = data.get("tails_block")
    if isinstance(tails, dict):
        _append_block_message(
            messages,
            tails,
            hermes_home=hermes_home,
            rows=rows,
            published_urls=published_urls,
        )

    rf = data.get("rf_conclusion") if isinstance(data.get("rf_conclusion"), dict) else {}
    if _block_publishable(rf):
        _append_block_message(
            messages,
            {**rf, "label": "ЗАКЛЮЧЕНИЕ"},
            hermes_home=hermes_home,
            rows=rows,
            heading_prefix="ЗАКЛЮЧЕНИЕ",
            attach_sources=False,
        )

    return messages


MAX_EMAIL_BODY_CHARS = 10_000


def format_digest_email_body(
    blocks_payload: dict[str, Any] | None = None,
    *,
    hermes_home: Path | None = None,
) -> tuple[str, str | None]:
    """
  Single email: header + intro + all region blocks with subheadings + one ИСТОЧНИКИ block.
    """
    data = blocks_payload if blocks_payload is not None else load_blocks_artifact(hermes_home)
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return "", None

    header = data.get("header") if isinstance(data.get("header"), dict) else {}
    title = str(header.get("title") or DIGEST_HEADER).strip()
    date_msk = str(header.get("date_msk") or "").strip()
    parts: list[str] = [title]
    if date_msk:
        parts.append(date_msk)

    intro = data.get("intro_overture") if isinstance(data.get("intro_overture"), dict) else {}
    if _block_publishable(intro):
        intro_text = strip_inline_citation_markers(str(intro.get("digest_text") or "")).strip()
        if intro_text:
            parts.extend(["", intro_text])

    rows = load_pipeline_assessment_rows(hermes_home)
    if not rows:
        rows = load_assessment_rows(hermes_home)
    all_used: list[str] = []

    for block in data.get("blocks") or []:
        if not isinstance(block, dict) or not _block_publishable(block):
            continue
        label = str(block.get("label") or block.get("id") or "").strip()
        text = strip_inline_citation_markers(str(block.get("digest_text") or "")).strip()
        if not text:
            continue
        parts.extend(["", f"{label}:", "", text])
        for nid in block.get("events_used") or []:
            if nid:
                all_used.append(str(nid))

    rf = data.get("rf_conclusion") if isinstance(data.get("rf_conclusion"), dict) else {}
    if _block_publishable(rf):
        rf_text = strip_inline_citation_markers(str(rf.get("digest_text") or "")).strip()
        if rf_text:
            parts.extend(["", "ЗАКЛЮЧЕНИЕ:", "", rf_text])

    body = "\n".join(parts).strip()
    if len(body) > MAX_EMAIL_BODY_CHARS:
        body = body[: MAX_EMAIL_BODY_CHARS - 20].rsplit("\n", 1)[0] + "\n\n[…усечено]"

    sources = build_sources_block(
        hermes_home=hermes_home,
        assessment_rows=rows,
        events_used_order=all_used,
        body=body,
    )
    return body, sources.strip() if sources else None
