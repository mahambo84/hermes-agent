#!/usr/bin/env python3
"""Улучшение атрибуции через соседей в embedding-пространстве."""

from __future__ import annotations

from typing import Any


def recover_actor_from_neighbors(
    current_citation: dict[str, Any],
    neighbors: list[dict[str, Any]],
    by_event_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    actor = current_citation.get("statement_actor", "")
    title = current_citation.get("statement_actor_title", "")
    if actor and actor != "requires_actor_resolution" and title and title != "requires_title_resolution":
        return current_citation
    for nb in neighbors:
        event = by_event_id.get(str(nb.get("event_id")))
        if not event:
            continue
        cits = event.get("citations") or []
        if not cits:
            continue
        cand = cits[0]
        cand_actor = cand.get("statement_actor", "")
        cand_title = cand.get("statement_actor_title", "")
        if cand_actor and cand_actor != "requires_actor_resolution":
            current_citation["statement_actor"] = cand_actor
        if cand_title and cand_title != "requires_title_resolution":
            current_citation["statement_actor_title"] = cand_title
        if current_citation.get("statement_actor") != "requires_actor_resolution":
            break
    return current_citation
