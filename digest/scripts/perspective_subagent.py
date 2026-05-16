"""
perspective_subagent.py — multi-perspective subagent (K2).

Принимает кластеры новостей и список перспектив (official / opposition /
international / analytical). Для каждой перспективы:
1. Фильтрует кластеры по `source_class_filter` и `language_hint`.
2. Группирует тезисы и формирует короткий блок (markdown).
3. Возвращает структуру `{perspective_id: {label, items: [...]}}`.

Вызывается из `topic_brief_run.py`. Не зависит от LLM напрямую — собирает
атрибутивные блоки. LLM получает их как материал в финальном prompt.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def filter_clusters(
    clusters: list[dict],
    *,
    source_class_filter: list[str] | None = None,
    language_hint: str | None = None,
) -> list[dict]:
    out: list[dict] = []
    for cluster in clusters:
        sources = cluster.get("sources", []) or []
        if source_class_filter:
            wanted = {c.upper() for c in source_class_filter}
            if not any((s.get("class", "").upper() in wanted) for s in sources):
                continue
        if language_hint:
            langs = {(s.get("language") or "").lower() for s in sources}
            if language_hint.lower() not in langs:
                continue
        out.append(cluster)
    return out


def build_perspective_block(perspective: dict, clusters: list[dict]) -> dict:
    pid = perspective["id"]
    items: list[dict] = []
    for cluster in clusters[: perspective.get("max_items", 6)]:
        items.append(
            {
                "title": cluster.get("title") or cluster.get("primary_title"),
                "summary": cluster.get("summary") or cluster.get("primary_summary") or "",
                "sources": [
                    {
                        "name": s.get("name") or s.get("source_id"),
                        "class": s.get("class"),
                        "url": s.get("url"),
                    }
                    for s in cluster.get("sources", [])
                ],
            }
        )
    return {
        "id": pid,
        "label": perspective.get("label", pid),
        "items": items,
        "missing": not items,
    }


def assemble(clusters: list[dict], perspectives: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in perspectives:
        filtered = filter_clusters(
            clusters,
            source_class_filter=p.get("source_class_filter"),
            language_hint=p.get("language_hint"),
        )
        out[p["id"]] = build_perspective_block(p, filtered)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-perspective subagent")
    parser.add_argument("--clusters", required=True, help="JSON-файл с кластерами")
    parser.add_argument("--profile", required=True, help="Profile YAML (topic_brief.yaml)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    import yaml

    profile = yaml.safe_load(Path(args.profile).read_text(encoding="utf-8"))
    perspectives = (profile.get("extras") or {}).get("perspective_subagents") or []
    clusters = json.loads(Path(args.clusters).read_text(encoding="utf-8"))
    if isinstance(clusters, dict):
        clusters = clusters.get("clusters") or clusters.get("items") or []

    result = assemble(clusters, perspectives)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "perspectives": list(result.keys()), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
