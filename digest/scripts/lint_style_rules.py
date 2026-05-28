#!/usr/bin/env python3
"""Lint digest_style_rules.yaml for duplicates, conflicts, and broken hint paths."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import yaml

HERMES_HOME = Path(__file__).resolve().parents[2]
RULES_PATH = HERMES_HOME / "digest_style_rules.yaml"


def lint_rules(doc: dict) -> dict:
    blockers: list[str] = []
    warnings: list[str] = []

    wrong_map: dict[str, list[str]] = defaultdict(list)
    tg = doc.get("terminology_guidelines") or {}
    pairs = tg.get("replacement_pairs") if isinstance(tg, dict) else {}
    if isinstance(pairs, dict):
        for cat, items in pairs.items():
            if not isinstance(items, list):
                continue
            for row in items:
                if not isinstance(row, dict):
                    continue
                w = str(row.get("wrong") or "").strip().lower()
                r = str(row.get("right") or "").strip()
                if not w:
                    continue
                wrong_map[w].append(f"{cat}:{r[:40]}")

    for w, targets in wrong_map.items():
        rights = {t.split(":", 1)[-1] for t in targets}
        if len(targets) > 1 and len(rights) > 1:
            blockers.append(f"conflicting terminology wrong={w!r}: {targets}")
        elif len(targets) > 1:
            warnings.append(f"duplicate terminology wrong={w!r}: {targets}")

    def _check_hints(obj: dict, prefix: str) -> None:
        for mode, block in (obj.get("content_modes") or {}).items():
            if isinstance(block, dict):
                rel = str(block.get("hints_file") or "").strip()
                if rel and not (HERMES_HOME / rel).is_file():
                    blockers.append(f"missing hints_file content_modes.{mode}: {rel}")
        paths = (obj.get("llm_authoring_policy") or {}).get("assessment_hints_paths") or {}
        if isinstance(paths, dict):
            for mode, rel in paths.items():
                rel_s = str(rel or "").strip()
                if rel_s and not (HERMES_HOME / rel_s).is_file():
                    blockers.append(f"missing assessment_hints_paths.{mode}: {rel_s}")

    _check_hints(doc, "")

    syria = doc.get("syria_topic_style_policy") or {}
    if isinstance(syria, dict):
        modes = syria.get("modes") or {}
        if isinstance(modes, dict):
            for name, block in modes.items():
                if isinstance(block, dict) and "$ref" in block:
                    warnings.append(f"syria_topic_style_policy.modes.{name} uses $ref (not expanded at runtime)")

    return {
        "rules_version": doc.get("composition_rules_version"),
        "blockers": blockers,
        "warnings": warnings,
        "ok": len(blockers) == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", default=str(RULES_PATH))
    args = parser.parse_args()
    path = Path(args.rules)
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        print(json.dumps({"ok": False, "blockers": ["invalid_yaml"]}, ensure_ascii=False))
        return 1
    result = lint_rules(doc)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
