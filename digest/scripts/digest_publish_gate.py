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
_ORPHAN_PRONOUN_LEAD_RE = re.compile(
    r"(?:^|\n\n)\s*(?:Она|Он)\s+(?:написала|заявил[аи]?|сказал[аи]?|отметил[аи]?)\s*[:\u2014-]",
    re.I,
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


_HARD_GATE_ERRORS = frozenset(
    {
        "no_blocks",
        "cjk_characters_in_body",
        "orphan_discussion_pronoun",
        "orphan_pronoun_lead",
        "site_chrome_in_body",
        "tg_digest_boilerplate_in_body",
        "empty_intro",
        "intro_not_bulleted",
    }
)


def _is_hard_gate_error(error: str) -> bool:
    if error in _HARD_GATE_ERRORS:
        return True
    if error.startswith("ungrounded_"):
        return True
    if error.startswith("rf_nabatieh"):
        return True
    if error.startswith("asia_pacific_in_ukraine:"):
        return True
    if error.startswith("rf_conclusion_missing_regions"):
        return True
    if error.startswith("rf_thread_not_in_body"):
        return True
    if error.startswith("block_unpublishable:"):
        return True
    if error.startswith("source_body_mismatch:"):
        return True
    if error.startswith("sources_unresolved:"):
        return True
    return False


def apply_cron_gate_soft_degrade(
    payload: dict[str, Any],
    errors: list[str],
) -> tuple[dict[str, Any], list[str]]:
    """
    Drop soft-gate failures (template RF, short block) and publish the rest as degraded.
    Returns (mutated_payload, remaining_hard_errors).
    """
    hard = [err for err in errors if _is_hard_gate_error(err)]
    soft = [err for err in errors if err not in hard]
    if not soft:
        return payload, hard

    drops: list[str] = list(payload.get("cron_gate_soft_drops") or [])
    blocks = payload.get("blocks") or []
    if not isinstance(blocks, list):
        blocks = []

    for err in soft:
        if err not in drops:
            drops.append(err)
        if err in ("rf_legacy_template", "rf_conclusion_too_short", "empty_rf_conclusion"):
            payload["rf_conclusion"] = {"digest_text": "", "events_used": []}
        elif err.startswith("block_too_short:"):
            rid = err.split(":", 1)[1]
            blocks = [b for b in blocks if isinstance(b, dict) and str(b.get("id") or "") != rid]
        elif err.startswith("block_unpublishable:"):
            rid = err.split(":", 1)[1]
            blocks = [b for b in blocks if isinstance(b, dict) and str(b.get("id") or "") != rid]
        elif err.startswith("cross_region:"):
            rid = err.split(":", 1)[1]
            blocks = [b for b in blocks if isinstance(b, dict) and str(b.get("id") or "") != rid]

    payload["blocks"] = blocks
    payload["cron_gate_soft_drops"] = drops
    payload["quality_flag"] = "degraded"
    return payload, hard


def needs_cron_gate_soft_degrade(errors: list[str]) -> bool:
    """True when cron should run apply_cron_gate_soft_degrade before publish."""
    return any(not _is_hard_gate_error(err) for err in errors)


def validate_blocks_payload(payload: dict[str, Any]) -> tuple[bool, list[str]]:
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
    if _ORPHAN_PRONOUN_LEAD_RE.search(blob):
        errors.append("orphan_pronoun_lead")

    try:
        from digest_prose_sanitizer import detect_site_chrome, detect_tg_digest_boilerplate  # noqa: WPS433

        if detect_site_chrome(blob):
            errors.append("site_chrome_in_body")
        if detect_tg_digest_boilerplate(blob):
            errors.append("tg_digest_boilerplate_in_body")
    except ImportError:
        pass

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
        try:
            from digest_content_quality import is_delegate_failure_paragraph  # noqa: WPS433

            if is_delegate_failure_paragraph(text):
                errors.append(f"block_unpublishable:{rid}")
        except ImportError:
            pass
        try:
            from digest_text_linter import lint_block  # noqa: WPS433

            lint_alerts = lint_block(block)
            if any(a.startswith("cross_region:") for a in lint_alerts):
                errors.append(f"cross_region:{rid}")
            if any(
                a.startswith(("delegate_failure:", "site_chrome:"))
                for a in lint_alerts
            ):
                errors.append(f"block_unpublishable:{rid}")
        except ImportError:
            pass
        try:
            from digest_prose_sanitizer import detect_site_chrome, detect_tg_digest_boilerplate  # noqa: WPS433

            if detect_site_chrome(text):
                errors.append(f"block_unpublishable:{rid}")
            elif detect_tg_digest_boilerplate(text):
                errors.append(f"block_unpublishable:{rid}")
        except ImportError:
            pass
        if block.get("sources_ok") is False:
            errors.append(f"source_body_mismatch:{rid}")
        else:
            try:
                from digest_content_quality import block_first_paragraph_source_overlap  # noqa: WPS433

                if not block_first_paragraph_source_overlap(block):
                    errors.append(f"source_body_mismatch:{rid}")
            except ImportError:
                pass
        try:
            from digest_content_quality import _ORPHAN_DEMONSTRATIVE_RE  # noqa: WPS433

            for para in re.split(r"\n\s*\n", text):
                if _ORPHAN_DEMONSTRATIVE_RE.search(para) and not re.search(
                    r"танкер|tagor|франц",
                    para,
                    re.I,
                ):
                    errors.append(f"orphan_demonstrative:{rid}")
                    break
        except ImportError:
            pass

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
        from digest_content_quality import (  # noqa: WPS433
            is_legacy_rf_conclusion_template,
            validate_rf_conclusion_grounding,
        )

        if isinstance(rf, dict) and is_legacy_rf_conclusion_template(str(rf.get("digest_text") or "")):
            errors.append("rf_legacy_template")
        if isinstance(rf, dict):
            grounded, ground_alerts = validate_rf_conclusion_grounding(
                str(rf.get("digest_text") or ""),
                [b for b in blocks if isinstance(b, dict)],
            )
            if not grounded:
                errors.extend(ground_alerts)
    except ImportError:
        pass

    hard_errors = [err for err in errors if _is_hard_gate_error(err)]
    return len(hard_errors) == 0, errors
