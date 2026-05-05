#!/usr/bin/env python3
"""
dahab_pro.py — агрегатор-адаптер для арабского OSINT-сайта Dahab.pro.

Использует web_render (playwright_stealth + persistent context).
Заголовки на арабском — перевод выполняется отдельным этапом конвейера
через LMStudio (вне этого скрипта, чтобы не блокировать на LLM).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from digest.scripts.aggregators._common import collect_aggregator, load_profile


DEFAULT_PROFILE = Path("/home/maksim/.hermes/digest/aggregator_profiles/dahab_pro.yaml")
DEFAULT_OUT = Path("/home/maksim/.hermes/digest/runtime/aggregator_dahab_pro_latest.json")


def main() -> int:
    parser = argparse.ArgumentParser(description="Dahab.pro aggregator collector")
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
