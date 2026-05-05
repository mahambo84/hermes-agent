#!/usr/bin/env python3
"""
Сохраняет обратную связь по выпуску:
- кнопка: точно / частично / доработать
- комментарий (обязателен для частично/доработать)
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


STORE = Path("/home/maksim/.hermes/digest/runtime/feedback_store.jsonl")
ALLOWED = {"точно", "частично", "доработать"}
COMMENT_REQUIRED = {"частично", "доработать"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Запись обратной связи по дайджесту")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--rating", required=True, choices=sorted(ALLOWED))
    parser.add_argument("--comment", default="")
    parser.add_argument("--source", default="telegram", choices=["telegram", "email"])
    args = parser.parse_args()

    comment = (args.comment or "").strip()
    if args.rating in COMMENT_REQUIRED and not comment:
        raise SystemExit("Для оценки 'частично' и 'доработать' требуется комментарий")

    record = {
        "feedback_id": uuid.uuid4().hex,
        "run_id": args.run_id,
        "rating_button": args.rating,
        "comment": comment,
        "source": args.source,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }

    STORE.parent.mkdir(parents=True, exist_ok=True)
    with STORE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(json.dumps({"status": "ok", "feedback_id": record["feedback_id"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
