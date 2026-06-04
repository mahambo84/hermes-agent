#!/usr/bin/env python3
"""Rebuild region blocks from approved theses + v6 finalize (no LLM)."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME = DIGEST_ROOT / "runtime"
BLOCKS_FILE = RUNTIME / "digest_blocks_latest.json"
ASSESSMENTS_FILE = RUNTIME / "news_assessments_latest.json"


def main() -> int:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    from digest_blocks_assembly import (  # noqa: WPS433
        MAX_BLOCK_CHARS,
        MAX_CONCLUSION_CHARS,
        _rf_conclusion_template_fallback,
        _thesis_fallback,
    )
    from digest_content_quality import (  # noqa: WPS433
        build_intro_from_block_leads,
        build_rf_conclusion_from_blocks,
        dedupe_blocks_payload,
        filter_events_for_block,
        explode_multi_topic_items,
        finalize_blocks_payload,
        format_digest_publication_header,
        group_assessment_variants,
        polish_block_prose,
        polish_intro_overture,
    )
    from digest_hermes_delegation import filter_approved_assessments  # noqa: WPS433
    from digest_language_guard import apply_language_fields  # noqa: WPS433
    from digest_assessment_routing import annotate_assessments_routing  # noqa: WPS433
    from digest_region_classifier import REGION_LABELS, plan_assembly_pools  # noqa: WPS433
    from digest_rf_conclusion_guard import validate_rf_conclusion  # noqa: WPS433
    from digest_source_policy import annotate_verification_meta  # noqa: WPS433
    from digest_geopolitical_actors import annotate_assessments_with_actors  # noqa: WPS433

    prev = {}
    if BLOCKS_FILE.is_file():
        prev = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))
    as_of = (
        os.environ.get("DIGEST_HEADER_AS_OF_UTC", "").strip()
        or str(prev.get("generated_at_utc") or "").strip()
        or "2026-05-24T03:06:42.260698+00:00"
    )

    assessments = json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))
    items = assessments.get("news_assessments") or []
    approved = filter_approved_assessments(items if isinstance(items, list) else [])
    approved = explode_multi_topic_items(approved)
    approved = annotate_verification_meta(approved)
    approved = annotate_assessments_with_actors(approved)
    approved = annotate_assessments_routing(approved)
    approved = group_assessment_variants(approved)

    assemble_ids, pools = plan_assembly_pools(approved)
    blocks_out: list[dict] = []
    for idx, rid in enumerate(assemble_ids):
        if rid not in pools or len(pools[rid]) < 1:
            continue
        label = REGION_LABELS.get(rid, rid)
        evs = filter_events_for_block(pools[rid], rid, mode="daily")
        next_label = "ЗАКЛЮЧЕНИЕ"
        if idx + 1 < len(assemble_ids):
            nxt = assemble_ids[idx + 1]
            next_label = REGION_LABELS.get(nxt, nxt)
        text, used, bindings = _thesis_fallback(evs, limit=10, region_id=rid)
        text = polish_block_prose(
            text,
            rid,
            evs,
            block_label=label,
            next_block_label=next_label,
            as_of_utc=as_of or None,
        )
        if len(text.strip()) < 80:
            continue
        entry: dict = {
            "id": rid,
            "label": label,
            "digest_text": text[:MAX_BLOCK_CHARS],
            "events_used": used,
            "event_count": len(evs),
            "sources_ok": True,
        }
        if bindings:
            entry["paragraph_bindings"] = bindings
        blocks_out.append(apply_language_fields(entry, text))

    intro_text, intro_used = build_intro_from_block_leads(blocks_out)
    if not intro_text.strip():
        from digest_content_quality import build_intro_from_assessments, polish_intro_overture  # noqa: WPS433

        intro_text, intro_used = build_intro_from_assessments(approved, blocks_out)
        intro_text = polish_intro_overture(intro_text, as_of_utc=as_of or None)
    else:
        from digest_content_quality import apply_publication_lexicon  # noqa: WPS433

        intro_text = apply_publication_lexicon(intro_text, as_of_utc=as_of or None)

    rf_text = build_rf_conclusion_from_blocks(blocks_out, max_chars=MAX_CONCLUSION_CHARS)
    rf_ok, rf_cleaned, _ = validate_rf_conclusion(rf_text, blocks_out)
    if rf_ok and rf_cleaned.strip():
        rf_text = rf_cleaned
    elif not rf_text.strip():
        rf_text = _rf_conclusion_template_fallback(blocks_out)

    payload: dict = {
        "status": "degraded",
        "version": "v2",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "digest_mode": "daily",
        "pipeline": "rebuild_blocks_from_assessments",
        "header": format_digest_publication_header(as_of_utc=as_of or None),
        "intro_overture": apply_language_fields(
            {"digest_text": intro_text, "events_used": intro_used},
            intro_text,
        ),
        "blocks": blocks_out,
        "tails_block": None,
        "rf_conclusion": apply_language_fields(
            {"digest_text": rf_text, "events_used": []},
            rf_text,
        ),
        "alerts": ["blocks_rebuilt_from_assessments_v6"],
    }
    payload = dedupe_blocks_payload(payload)
    payload = finalize_blocks_payload(payload, approved)
    BLOCKS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("## DIGEST_BLOCKS_REBUILD ok blocks=", len(blocks_out), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
