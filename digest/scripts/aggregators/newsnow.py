#!/usr/bin/env python3
"""
newsnow.py — агрегатор-адаптер для NewsNow.co.uk.

Использует web_render (playwright_stealth + persistent context) и YAML-профиль.
Возвращает список ссылок на оригиналы по каждой категории.

Usage:
    python3 -m digest.scripts.aggregators.newsnow [--profile PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from digest.scripts.aggregators._common import collect_aggregator, load_profile


DEFAULT_PROFILE = Path("/home/maksim/.hermes/digest/aggregator_profiles/newsnow.yaml")
DEFAULT_OUT = Path("/home/maksim/.hermes/digest/runtime/aggregator_newsnow_latest.json")


def main() -> int:
    parser = argparse.ArgumentParser(description="NewsNow aggregator collector")
    parser.add_argument("--profile", default=str(DEFAULT_PROFILE))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    profile = load_profile(args.profile)
    result = collect_aggregator(profile)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"sections": len(result["items"]), "errors": len(result["errors"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
