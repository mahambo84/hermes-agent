#!/usr/bin/env python3
"""Assign primary_region to news assessments for per-block digest assembly (OKSM v3)."""

from __future__ import annotations

from typing import Any

from digest_oksm_classifier import (  # noqa: WPS433
    OTHER_WORLD_ID,
    OTHER_WORLD_LABEL,
    classify_publication_block,
    group_by_publication_block,
    publication_assembly_plan,
    region_block_order,
    region_labels,
)

RegionId = str

PILOT_REGION_ORDER: list[tuple[RegionId, str]] = [
    (rid, region_labels().get(rid, rid)) for rid in region_block_order()
]

REGION_LABELS: dict[RegionId, str] = region_labels()

TAILS_BLOCK_ID: RegionId = "tails"
TAILS_BLOCK_LABEL = "Прочее и выпавшие хвосты"

REGION_PATTERNS = {}  # back-compat stub

_OTHER_ID: RegionId = OTHER_WORLD_ID


def _blob(item: dict[str, Any]) -> str:
    parts = [
        str(item.get("thesis") or ""),
        str(item.get("title") or ""),
        " ".join(str(t) for t in (item.get("region_tags") or [])),
    ]
    return " ".join(parts).lower()


def score_regions(text: str) -> dict[RegionId, int]:
    from digest_content_quality import region_hits  # noqa: WPS433

    scores = region_hits(text)
    scores[_OTHER_ID] = 0
    return scores


def classify_primary_region(item: dict[str, Any]) -> RegionId:
    return classify_publication_block(item)


def annotate_assessments(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from digest_oksm_classifier import annotate_items  # noqa: WPS433

    return annotate_items(items)


def group_by_region(
    items: list[dict[str, Any]],
    *,
    region_ids: list[RegionId] | None = None,
) -> dict[RegionId, list[dict[str, Any]]]:
    return group_by_publication_block(items, block_ids=region_ids)


def plan_assembly_pools(
    items: list[dict[str, Any]],
) -> tuple[list[RegionId], dict[RegionId, list[dict[str, Any]]]]:
    groups = group_by_publication_block(items)
    return publication_assembly_plan(groups)
