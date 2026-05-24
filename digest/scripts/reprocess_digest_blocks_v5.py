#!/usr/bin/env python3
"""Re-apply digest v5 composition rules to an existing blocks artifact (no collect)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME = DIGEST_ROOT / "runtime"
BLOCKS_FILE = RUNTIME / "digest_blocks_latest.json"
ASSESSMENTS_FILE = RUNTIME / "news_assessments_latest.json"


def main() -> int:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    if not BLOCKS_FILE.is_file():
        print("missing digest_blocks_latest.json", file=sys.stderr)
        return 1
    if not ASSESSMENTS_FILE.is_file():
        print("missing news_assessments_latest.json", file=sys.stderr)
        return 1

    from digest_blocks_assembly import MAX_CONCLUSION_CHARS, _rf_conclusion_template_fallback  # noqa: WPS433
    from digest_content_quality import (  # noqa: WPS433
        build_intro_from_block_leads,
        build_rf_conclusion_from_blocks,
        dedupe_blocks_payload,
        finalize_blocks_payload,
        format_digest_publication_header,
        polish_intro_overture,
    )
    from digest_rf_conclusion_guard import validate_rf_conclusion  # noqa: WPS433
    from digest_hermes_delegation import filter_approved_assessments  # noqa: WPS433
    from digest_language_guard import apply_language_fields, language_quality_report  # noqa: WPS433

    payload = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))
    assessments = json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))
    items = assessments.get("news_assessments") or []
    approved = filter_approved_assessments(items if isinstance(items, list) else [])

    as_of = str(payload.get("generated_at_utc") or "").strip()
    payload["header"] = format_digest_publication_header(as_of_utc=as_of or None)

    blocks = payload.get("blocks") or []
    intro_text, intro_used = build_intro_from_block_leads(blocks)
    if not intro_text.strip():
        from digest_content_quality import build_intro_from_assessments  # noqa: WPS433

        intro_text, intro_used = build_intro_from_assessments(approved, blocks)
        intro_text = polish_intro_overture(intro_text)
    else:
        from digest_content_quality import apply_publication_lexicon  # noqa: WPS433

        intro_text = apply_publication_lexicon(intro_text, as_of_utc=as_of or None)

    payload["intro_overture"] = apply_language_fields(
        {"digest_text": intro_text, "events_used": intro_used},
        intro_text,
    )

    rf = payload.get("rf_conclusion") if isinstance(payload.get("rf_conclusion"), dict) else {}
    rf_text = str(rf.get("digest_text") or "").strip()
    rf_ok, rf_cleaned, rf_alerts = validate_rf_conclusion(rf_text, blocks)
    if rf_ok and rf_cleaned.strip():
        rf_text = rf_cleaned
    else:
        rf_text = build_rf_conclusion_from_blocks(blocks, max_chars=MAX_CONCLUSION_CHARS)
        if not rf_text.strip():
            rf_text = _rf_conclusion_template_fallback(blocks)[:MAX_CONCLUSION_CHARS]
        payload["alerts"] = list(payload.get("alerts") or []) + ["rf_conclusion_rebuilt_v6"]
        if rf_alerts:
            payload["alerts"] = list(payload.get("alerts") or []) + rf_alerts
    payload["rf_conclusion"] = apply_language_fields(
        {"digest_text": rf_text, "events_used": rf.get("events_used") or []},
        rf_text,
    )
    lang = language_quality_report(rf_text)
    payload["rf_conclusion"].update(lang)

    payload = dedupe_blocks_payload(payload)
    payload = finalize_blocks_payload(payload, approved)
    payload["status"] = payload.get("status") or "degraded"

    BLOCKS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("## DIGEST_BLOCKS_REPROCESS_V5 ok", flush=True)
    print(json.dumps({"status": payload.get("status"), "blocks": len(blocks)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
