#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Исполнитель стадий конвейера дайджеста (stub + загрузка подсказок из профиля Hermes)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

HERMES_ROOT = Path(os.environ.get("HERMES_REPO_ROOT", "/home/maksim/.hermes")).resolve()

PROFILE_BY_STAGE = {
    "enrich": "infocollector",
    "analyze": "infoanalyst",
    "validate": "infovalidator",
    "critique": "infovalidator",
}


def load_profile_yaml(profile_name: str) -> dict[str, Any]:
    """Читает profiles/<name>/config.yaml при наличии (для будущего LLM-backend)."""
    path = HERMES_ROOT / "profiles" / profile_name / "config.yaml"
    if not path.is_file():
        return {}
    try:
        import yaml

        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _citation_from_event(ev: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_url": ev.get("source_url"),
        "statement_actor": "",
        "statement_actor_title": "",
        "statement_context": "pipeline_stub",
        "quote": "",
        "published_at": ev.get("published_at"),
        "confidence": float(ev.get("confidence", 0.5) or 0.5),
    }


def run_pipeline_stages_delegate(
    event: dict[str, Any],
    item_dir: Path,
    *,
    author_retry: bool = False,
) -> dict[str, dict[str, Any]]:
    """Три Hermes leaf-субагента (delegate_task); при ошибке — исключение наверх."""
    from digest_hermes_delegation import run_event_full_cascade

    return run_event_full_cascade(event, item_dir, author_retry=author_retry)


def run_pipeline_critique_delegate(
    event: dict[str, Any],
    core_three: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Один субагент-критик через delegate_task."""
    from digest_hermes_delegation import run_critique_delegation

    return run_critique_delegation(event, core_three)


def run_stage_stub(
    stage: str,
    event: dict[str, Any],
    prev: dict[str, Any] | None,
) -> dict[str, Any]:
    """Детерминированная стадия без LLM: переносит поля evidence в контракт стадий."""
    profile = PROFILE_BY_STAGE.get(stage, "default")
    profile_cfg = load_profile_yaml(profile)
    digest_hint = (
        ((profile_cfg.get("digest_pipeline") or {}) if isinstance(profile_cfg, dict) else {})
        or {}
    )

    if stage == "enrich":
        return {
            "stage": stage,
            "status": "ok",
            "profile": profile,
            "profile_digest_hint_keys": list(digest_hint.keys()) if isinstance(digest_hint, dict) else [],
            "payload": {
                "title": event.get("title"),
                "source_url": event.get("source_url"),
                "source_feed": event.get("source_feed"),
                "cluster_domains": event.get("cluster_domains", []),
                "requires_verification": bool(event.get("requires_verification")),
            },
        }

    if stage == "analyze":
        base = (prev or {}).get("payload") or {}
        return {
            "stage": stage,
            "status": "ok",
            "profile": profile,
            "payload": {
                "thesis": base.get("title") or event.get("title"),
                "significance_1_10": int(event.get("significance_1_10", 5) or 5),
                "novelty": event.get("novelty", "new_event"),
                "confidence": float(event.get("confidence", 0.5) or 0.5),
            },
        }

    if stage == "validate":
        an = (prev or {}).get("payload") or {}
        issues: list[str] = []
        if not (an.get("thesis") or "").strip():
            issues.append("empty_thesis")
        ok = len(issues) == 0
        return {
            "stage": stage,
            "status": "ok",
            "profile": profile,
            "payload": {"ok": ok, "issues": issues},
        }

    if stage == "critique":
        # * critique вызывается из цикла с номером раунда во внешнем артефакте; здесь заглушка «одобрено».
        val = (prev or {}).get("payload") or {}
        ok = bool(val.get("ok", True))
        return {
            "stage": stage,
            "status": "ok",
            "profile": profile,
            "payload": {"approved": ok, "notes": [] if ok else ["stub_requires_review"]},
        }

    return {"stage": stage, "status": "error", "profile": profile, "payload": {"error": "unknown_stage"}}


def build_final_assessment(
    event: dict[str, Any],
    stage_outputs: dict[str, dict[str, Any]],
    *,
    pipeline_backend: str = "stub",
) -> dict[str, Any]:
    """Собирает одну запись news_assessments из результатов стадий."""
    enrich = stage_outputs.get("enrich", {}).get("payload") or {}
    analyze = stage_outputs.get("analyze", {}).get("payload") or {}
    validate = stage_outputs.get("validate", {}).get("payload") or {}
    thesis = (analyze.get("thesis") or enrich.get("title") or event.get("title") or "").strip()
    significance = int(analyze.get("significance_1_10", event.get("significance_1_10", 5)) or 5)
    confidence = float(analyze.get("confidence", event.get("confidence", 0.5)) or 0.5)
    requires = bool(enrich.get("requires_verification") or event.get("requires_verification"))
    if validate and not validate.get("ok", True):
        requires = True

    title_lower = (thesis or "").lower()
    if any(k in title_lower for k in ("министр", "президент", "совбез", "foreign minister", "white house")):
        style_profile = "official_statement"
    else:
        style_profile = "media_analytic"

    return {
        "news_id": event.get("event_id"),
        "thesis": thesis,
        "significance_1_10": significance,
        "novelty": analyze.get("novelty") or event.get("novelty", "new_event"),
        "confidence": confidence,
        "subject_mappings": [
            {
                "subject_group": "neutral",
                "subject_entity": "global",
                "subject_role": "initiator",
                "stance_type": "concern",
                "confidence": confidence,
            }
        ],
        "citations": [_citation_from_event(event)],
        "rf_interest_link": "needs_editorial_assessment",
        "style_profile": style_profile,
        "requires_verification": requires,
        "pipeline_meta": {
            "stages_completed": list(stage_outputs.keys()),
            "stub": pipeline_backend == "stub",
            "backend": pipeline_backend,
            "validate_issues": validate.get("issues") if isinstance(validate, dict) else [],
        },
    }
