#!/usr/bin/env python3
"""Векторная кластеризация и kNN для событий."""

from __future__ import annotations

import math
from typing import Any


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def cluster_vectors(
    event_ids: list[str],
    vectors: list[list[float]],
    threshold_dup: float = 0.94,
    threshold_update: float = 0.86,
) -> dict[str, Any]:
    clusters: dict[str, list[str]] = {}
    neighbors: dict[str, list[dict[str, float | str]]] = {eid: [] for eid in event_ids}
    cluster_of: dict[str, str] = {}
    for i, eid in enumerate(event_ids):
        best_cluster = None
        best_sim = -1.0
        for cid, members in clusters.items():
            rep_idx = event_ids.index(members[0])
            sim = cosine_similarity(vectors[i], vectors[rep_idx])
            if sim > best_sim:
                best_sim = sim
                best_cluster = cid
        if best_cluster is None or best_sim < threshold_update:
            cid = f"cluster_{len(clusters) + 1}"
            clusters[cid] = [eid]
            cluster_of[eid] = cid
        else:
            clusters[best_cluster].append(eid)
            cluster_of[eid] = best_cluster
        for j, other_id in enumerate(event_ids):
            if i == j:
                continue
            sim = cosine_similarity(vectors[i], vectors[j])
            if sim >= threshold_update:
                neighbors[eid].append({"event_id": other_id, "similarity": round(sim, 4)})
        neighbors[eid].sort(key=lambda x: x["similarity"], reverse=True)
        neighbors[eid] = neighbors[eid][:5]
    duplicate_flags = {}
    for eid in event_ids:
        top_sim = neighbors[eid][0]["similarity"] if neighbors[eid] else 0.0
        duplicate_flags[eid] = top_sim >= threshold_dup
    return {
        "clusters": clusters,
        "cluster_of": cluster_of,
        "neighbors": neighbors,
        "duplicate_flags": duplicate_flags,
    }
