#!/usr/bin/env python3
"""Load digest_style_rules.yaml into compiled regex rules for quality and routing."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

HERMES_HOME = Path(__file__).resolve().parents[2]
RULES_PATH = HERMES_HOME / "digest_style_rules.yaml"


@lru_cache(maxsize=1)
def load_rules_document() -> dict[str, Any]:
    if not RULES_PATH.is_file():
        return {}
    try:
        data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def composition_rules_version() -> str:
    doc = load_rules_document()
    return str(doc.get("composition_rules_version") or "v11")


def rules_hash() -> str:
    if not RULES_PATH.is_file():
        return ""
    raw = RULES_PATH.read_bytes()
    return hashlib.sha256(raw).hexdigest()[:16]


def _compile(pat: str, flags: int = re.I) -> re.Pattern[str]:
    return re.compile(pat, flags)


@lru_cache(maxsize=1)
def paragraph_reject_patterns() -> list[dict[str, Any]]:
    doc = load_rules_document()
    raw = doc.get("paragraph_reject_patterns") or []
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for row in raw:
        if not isinstance(row, dict):
            continue
        pat = str(row.get("pattern") or "").strip()
        if not pat:
            continue
        regions = row.get("regions") or ["*"]
        if not isinstance(regions, list):
            regions = ["*"]
        out.append(
            {
                "id": str(row.get("id") or ""),
                "regex": _compile(pat),
                "regions": [str(r) for r in regions],
                "severity": str(row.get("severity") or "error"),
            }
        )
    return out


def paragraph_rejected(paragraph: str, region_id: str) -> tuple[bool, str | None]:
    chunk = (paragraph or "").strip()
    if not chunk:
        return True, "empty"
    rid = str(region_id or "")
    for rule in paragraph_reject_patterns():
        regions = rule["regions"]
        if "*" not in regions and rid not in regions:
            continue
        if rule["regex"].search(chunk):
            return True, str(rule.get("id") or "reject")
    return False, None


@lru_cache(maxsize=32)
def region_routing_rules(region_id: str) -> dict[str, Any]:
    doc = load_rules_document()
    routing = doc.get("region_routing_rules") or {}
    if not isinstance(routing, dict):
        return {}
    block = routing.get(region_id) or {}
    return block if isinstance(block, dict) else {}


def region_paragraph_forbidden(
    paragraph: str,
    region_id: str,
    *,
    ukraine_markers_re: re.Pattern[str] | None = None,
    asia_pacific_re: re.Pattern[str] | None = None,
    europe_soft_re: re.Pattern[str] | None = None,
    europe_keep_re: re.Pattern[str] | None = None,
    me_orphan_re: re.Pattern[str] | None = None,
    me_orphan_unless_re: re.Pattern[str] | None = None,
    asia_filler_re: re.Pattern[str] | None = None,
) -> bool:
    """Return True if paragraph must be dropped for this region block."""
    chunk = (paragraph or "").strip()
    if not chunk:
        return True
    rid = str(region_id or "")

    if rid in ("ukraine_line", "ukraine") and asia_pacific_re and ukraine_markers_re:
        if asia_pacific_re.search(chunk) and not ukraine_markers_re.search(chunk):
            return True

    if rid == "europe" and europe_soft_re:
        if europe_keep_re and europe_keep_re.search(chunk):
            return False
        if europe_soft_re.search(chunk):
            return True

    if rid == "middle_east" and me_orphan_re:
        low = chunk.lower()
        if me_orphan_re.search(low):
            if me_orphan_unless_re and me_orphan_unless_re.search(low):
                return False
            return True

    if rid == "asia" and asia_filler_re and asia_filler_re.search(chunk):
        return True

    rejected, _ = paragraph_rejected(chunk, rid)
    if rejected:
        return True
    forbidden, _ = thesis_forbidden(chunk)
    return forbidden


def intro_bullet_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("intro_bullet_policy") or {}
    return pol if isinstance(pol, dict) else {}


def rf_conclusion_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("rf_conclusion_policy") or {}
    return pol if isinstance(pol, dict) else {}


def assessment_routing_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("assessment_routing_policy") or {}
    return pol if isinstance(pol, dict) else {}


@lru_cache(maxsize=1)
def replace_rules_pairs() -> list[tuple[str, str]]:
    doc = load_rules_document()
    raw = doc.get("replace_rules") or []
    pairs: list[tuple[str, str]] = []
    if not isinstance(raw, list):
        return pairs
    for row in raw:
        if not isinstance(row, dict):
            continue
        src = str(row.get("from") or "").strip()
        dst = str(row.get("to") or "").strip()
        if src and dst:
            pairs.append((src, dst))
    pairs.sort(key=lambda p: -len(p[0]))
    return pairs


def apply_style_replace_rules(text: str) -> str:
    """Apply author replace_rules from digest_style_rules.yaml (longest match first)."""
    out = text or ""
    for src, dst in replace_rules_pairs():
        out = re.sub(re.escape(src), dst, out, flags=re.I)
    return out


@lru_cache(maxsize=1)
def terminology_replacement_pairs() -> list[tuple[str, str, re.Pattern[str] | None]]:
    doc = load_rules_document()
    tg = doc.get("terminology_guidelines") or {}
    raw = tg.get("replacement_pairs") if isinstance(tg, dict) else {}
    pairs: list[tuple[str, str, re.Pattern[str] | None]] = []
    if not isinstance(raw, dict):
        return pairs
    for items in raw.values():
        if not isinstance(items, list):
            continue
        for row in items:
            if not isinstance(row, dict):
                continue
            src = str(row.get("wrong") or "").strip()
            dst = str(row.get("right") or "").strip()
            if not src or not dst:
                continue
            if dst.lower().startswith("указывать"):
                continue
            if len(dst) > 120:
                continue
            only_if = str(row.get("only_if") or "").strip()
            ctx_re: re.Pattern[str] | None = None
            if only_if:
                try:
                    ctx_re = re.compile(only_if, re.I)
                except re.error:
                    ctx_re = None
            pairs.append((src, dst, ctx_re))
    pairs.sort(key=lambda p: -len(p[0]))
    return pairs


def _terminology_replace_pattern(src: str) -> str:
    """Acronym pairs (short ALL-CAPS) use word boundaries to avoid breaking «области» etc."""
    s = (src or "").strip()
    letters = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", s)
    if len(s) <= 5 and letters and letters.upper() == letters:
        return r"(?<![а-яёА-ЯЁa-zA-Z])" + re.escape(s) + r"(?![а-яёА-ЯЁa-zA-Z])"
    return re.escape(s)


def apply_terminology_replacements(text: str) -> str:
    """Apply terminology_guidelines.replacement_pairs when enabled."""
    doc = load_rules_document()
    tg = doc.get("terminology_guidelines") or {}
    if isinstance(tg, dict) and tg.get("enabled") is False:
        return text or ""
    out = text or ""
    for src, dst, ctx_re in terminology_replacement_pairs():
        if ctx_re is not None and not ctx_re.search(out):
            continue
        out = re.sub(_terminology_replace_pattern(src), dst, out, flags=re.I)
    return out


@lru_cache(maxsize=1)
def compiled_forbid_prose_patterns() -> list[dict[str, Any]]:
    """Collect forbid_prose_patterns from content_modes and syria policy."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []

    def _add(pattern: str, source: str) -> None:
        pat = (pattern or "").strip()
        if not pat or pat in seen:
            return
        seen.add(pat)
        pid = pat[:48].replace(" ", "_")
        out.append({"id": f"forbid_{pid}", "pattern": pat, "source": source})

    doc = load_rules_document()
    modes = doc.get("content_modes") or {}
    if isinstance(modes, dict):
        for mode_name, block in modes.items():
            if not isinstance(block, dict):
                continue
            for p in block.get("forbid_prose_patterns") or []:
                _add(str(p), f"content_modes.{mode_name}")

    syria = doc.get("syria_topic_style_policy") or {}
    if isinstance(syria, dict):
        smodes = syria.get("modes") or {}
        if isinstance(smodes, dict):
            for mode_name, block in smodes.items():
                if not isinstance(block, dict):
                    continue
                for p in block.get("forbid_prose_patterns") or []:
                    _add(str(p), f"syria.{mode_name}")

    return out


def thesis_forbidden(text: str) -> tuple[bool, str | None]:
    """Return True if thesis matches any forbid_prose substring pattern."""
    chunk = (text or "").strip()
    if not chunk:
        return False, None
    low = chunk.lower()
    for row in compiled_forbid_prose_patterns():
        pat = str(row.get("pattern") or "")
        if pat and pat.lower() in low:
            return True, str(row.get("id") or "forbid_prose")
    return False, None


def content_modes() -> dict[str, Any]:
    doc = load_rules_document()
    raw = doc.get("content_modes") or {}
    return raw if isinstance(raw, dict) else {}


def topic_style_overrides() -> dict[str, Any]:
    doc = load_rules_document()
    raw = doc.get("topic_style_overrides") or {}
    return raw if isinstance(raw, dict) else {}


def topic_style_override(topic: str) -> dict[str, Any]:
    overrides = topic_style_overrides()
    block = overrides.get(topic) or {}
    return block if isinstance(block, dict) else {}


def llm_authoring_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("llm_authoring_policy") or {}
    return pol if isinstance(pol, dict) else {}


def assessment_hints_path(mode: str) -> Path | None:
    """Resolve hints file for content mode (media_analytics, official_statements, digest_brief)."""
    pol = llm_authoring_policy()
    paths = pol.get("assessment_hints_paths") or {}
    if not isinstance(paths, dict):
        paths = {}
    rel = str(paths.get(mode) or "").strip()
    if not rel:
        cm = content_modes().get(mode) or {}
        if isinstance(cm, dict):
            rel = str(cm.get("hints_file") or "").strip()
    if not rel:
        return None
    p = HERMES_HOME / rel
    return p if p.is_file() else None


def syria_topic_style_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("syria_topic_style_policy") or {}
    return pol if isinstance(pol, dict) else {}


def syria_thesis_re() -> re.Pattern[str] | None:
    pol = topic_style_override("syria") or syria_topic_style_policy()
    pat = str(pol.get("applies_when_thesis_matches") or "").strip()
    if not pat:
        return None
    try:
        return re.compile(pat, re.I)
    except re.error:
        return None


def document_quality_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("document_quality_policy") or {}
    return pol if isinstance(pol, dict) else {}


def foreign_reaction_layout_policy() -> dict[str, Any]:
    doc = load_rules_document()
    pol = doc.get("foreign_reaction_layout_policy") or {}
    return pol if isinstance(pol, dict) else {}


def phrase_equivalences() -> list[dict[str, Any]]:
    doc = load_rules_document()
    raw = doc.get("phrase_equivalences") or []
    return [r for r in raw if isinstance(r, dict)]


def preferred_expressions() -> dict[str, Any]:
    doc = load_rules_document()
    raw = doc.get("preferred_expressions") or {}
    return raw if isinstance(raw, dict) else {}


@lru_cache(maxsize=1)
def assessment_pre_route_rules() -> list[dict[str, Any]]:
    pol = assessment_routing_policy()
    raw = pol.get("pre_route_overrides") or []
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for row in raw:
        if not isinstance(row, dict):
            continue
        if_pat = str(row.get("if_thesis_matches") or "").strip()
        unless_pat = str(row.get("unless_thesis_matches") or "").strip()
        if not if_pat:
            continue
        compiled: dict[str, Any] = {
            "id": str(row.get("id") or ""),
            "if_re": _compile(if_pat),
            "unless_re": _compile(unless_pat) if unless_pat else None,
            "force_primary_region": row.get("force_primary_region"),
            "add_geo_tag": row.get("add_geo_tag"),
            "set_topic_class": row.get("set_topic_class"),
            "demote_significance": int(row.get("demote_significance") or 0),
        }
        out.append(compiled)
    return out
