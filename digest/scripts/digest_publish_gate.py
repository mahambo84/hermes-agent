#!/usr/bin/env python3
"""Pre-publish validation gate for digest_blocks artifact."""

from __future__ import annotations

import re
from typing import Any

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+")
_ORPHAN_DISCUSSION_RE = re.compile(
    r"^В ходе обсуждения\s+(?:она|он|они)\s+затронул",
    re.I | re.M,
)


def _collect_text_blob(payload: dict[str, Any]) -> str:
    parts: list[str] = []
    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        parts.append(str(intro.get("digest_text") or ""))
    for block in payload.get("blocks") or []:
        if isinstance(block, dict):
            parts.append(str(block.get("digest_text") or ""))
    rf = payload.get("rf_conclusion")
    if isinstance(rf, dict):
        parts.append(str(rf.get("digest_text") or ""))
    return "\n".join(parts)


def validate_blocks_payload(payload: dict[str, Any]) -> tuple[bool, list[str]]:
    """
    Return (ok, errors). Blocks publish only when ok is True.
    """
    errors: list[str] = []
    if not isinstance(payload, dict):
        return False, ["payload_not_dict"]

    blocks = payload.get("blocks") or []
    if not isinstance(blocks, list) or not blocks:
        errors.append("no_blocks")

    blob = _collect_text_blob(payload).lower()
    if _CJK_RE.search(blob):
        errors.append("cjk_characters_in_body")

    if _ORPHAN_DISCUSSION_RE.search(blob):
        errors.append("orphan_discussion_pronoun")

    rf = payload.get("rf_conclusion")
    rf_text = str(rf.get("digest_text") or "").lower() if isinstance(rf, dict) else ""
    blocks_only = "\n".join(
        str(b.get("digest_text") or "")
        for b in blocks
        if isinstance(b, dict)
    ).lower()
    if re.search(r"набатия", rf_text) and not re.search(r"набат|бейрут|ливан", blocks_only, re.I):
        errors.append("rf_nabatieh_ungrounded")

    try:
        from digest_rules_registry import rf_conclusion_policy  # noqa: WPS433

        pol = rf_conclusion_policy()
        for rule in pol.get("forbid_ungrounded_placeholders") or []:
            if not isinstance(rule, dict):
                continue
            placeholder = str(rule.get("placeholder") or "").lower()
            require = str(rule.get("require_in_blocks") or "")
            if placeholder and placeholder in blob and require:
                if not re.search(require, blob, re.I):
                    errors.append(f"ungrounded_{placeholder}")
    except ImportError:
        pass

    for block in blocks:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "")
        text = str(block.get("digest_text") or "").strip()
        if len(text) < 80:
            errors.append(f"block_too_short:{rid}")
        if rid in ("ukraine_line", "ukraine"):
            if re.search(r"азиатско[-\s]?тихоокеан", text, re.I) and not re.search(
                r"украин|всу|зеленск|gripen|азов|мотострелков",
                text,
                re.I,
            ):
                errors.append(f"asia_pacific_in_ukraine:{rid}")

    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        intro_text = str(intro.get("digest_text") or "")
        if not intro_text.strip():
            errors.append("empty_intro")
        elif "—" not in intro_text and "стали:" not in intro_text.lower():
            errors.append("intro_not_bulleted")

    if isinstance(rf, dict):
        rf_text = str(rf.get("digest_text") or "").strip()
        if not rf_text:
            errors.append("empty_rf_conclusion")
        elif len(rf_text) < 120:
            errors.append("rf_conclusion_too_short")

    try:
        from digest_content_quality import is_legacy_rf_conclusion_template  # noqa: WPS433

        if isinstance(rf, dict) and is_legacy_rf_conclusion_template(str(rf.get("digest_text") or "")):
            errors.append("rf_legacy_template")
    except ImportError:
        pass

    return len(errors) == 0, errors
