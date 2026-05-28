#!/usr/bin/env python3
"""Pre-route assessments: topic_class, geo_tags, region overrides before block pools."""

from __future__ import annotations

import re
from typing import Any

_MILITARY_HINTS = re.compile(
    r"\b(всу|вс\s*рф|удар|дрон|обстрел|фронт|оккуп|военн|перемири|совбез|"
    r"бпла|ракет|артиллер|наступлен|эскалац|санкц|nato)\w*",
    re.I,
)


def _thesis_blob(item: dict[str, Any]) -> str:
    return " ".join(
        [
            str(item.get("thesis") or ""),
            str(item.get("title") or ""),
            " ".join(str(t) for t in (item.get("region_tags") or [])),
        ]
    )


def apply_assessment_pre_route(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate and adjust assessments per digest_style_rules assessment_routing_policy."""
    try:
        from digest_rules_registry import assessment_pre_route_rules, assessment_routing_policy  # noqa: WPS433
    except ImportError:
        return items

    pol = assessment_routing_policy()
    default_class = str(pol.get("default_topic_class") or "military_political")
    rules = assessment_pre_route_rules()
    out: list[dict[str, Any]] = []

    for raw in items:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        blob = _thesis_blob(item)
        item.setdefault("topic_class", default_class)
        tags = item.get("geo_tags")
        if not isinstance(tags, list):
            tags = []
        tag_set = {str(t).strip() for t in tags if str(t).strip()}

        for rule in rules:
            if not rule["if_re"].search(blob):
                continue
            unless_re = rule.get("unless_re")
            if unless_re is not None and unless_re.search(blob):
                continue
            force_region = rule.get("force_primary_region")
            if force_region:
                item["primary_region"] = str(force_region)
                item["publication_block"] = str(force_region)
            geo = rule.get("add_geo_tag")
            if geo:
                tag_set.add(str(geo))
            topic = rule.get("set_topic_class")
            if topic:
                item["topic_class"] = str(topic)
            demote = int(rule.get("demote_significance") or 0)
            if demote:
                try:
                    sig = int(item.get("significance_1_10") or 0)
                    item["significance_1_10"] = max(1, sig - demote)
                except (TypeError, ValueError):
                    pass

        if not _MILITARY_HINTS.search(blob) and item.get("topic_class") == "domestic_soft":
            try:
                sig = int(item.get("significance_1_10") or 0)
                if sig < 6:
                    item["significance_1_10"] = max(1, sig - 1)
            except (TypeError, ValueError):
                pass

        item["geo_tags"] = sorted(tag_set)
        out.append(item)
    return out


def annotate_assessments_routing(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Entry point: ensure schema fields then pre-route."""
    from digest_region_classifier import annotate_assessments  # noqa: WPS433

    base = annotate_assessments(items)
    return apply_assessment_pre_route(base)
