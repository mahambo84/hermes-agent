#!/usr/bin/env python3
"""Сборка/обновление digest/data/oksm_registry.json из внешней выгрузки (опционально)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "oksm_registry.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        help="JSON с полями countries[] (code, name_ru, aliases, macro)",
    )
    parser.add_argument("--check", action="store_true", help="Only validate embedded file")
    args = parser.parse_args()

    if args.check or not args.input:
        if not DATA_FILE.is_file():
            print(json.dumps({"ok": False, "error": "missing oksm_registry.json"}, ensure_ascii=False))
            return 1
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        n = len(data.get("countries") or [])
        print(json.dumps({"ok": True, "countries": n, "path": str(DATA_FILE)}, ensure_ascii=False))
        return 0

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "written": str(DATA_FILE)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
