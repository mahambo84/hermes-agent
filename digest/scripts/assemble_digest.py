#!/usr/bin/env python3
"""Финальная сборка дайджеста из per-news оценок."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

_FEED_DUMP_RE = re.compile(r"Related news from the same feed includes:", re.I)
_MIN_CYRILLIC_RATIO = 0.35
_MAX_THESIS_CHARS = 2200


RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
NEWS_ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
DIGEST_DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"


def load_news_assessments() -> dict:
    if not NEWS_ASSESSMENTS_FILE.exists():
        return {"report_type": "daily", "news_assessments": []}
    return json.loads(NEWS_ASSESSMENTS_FILE.read_text(encoding="utf-8"))


def _cyrillic_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    cyr = sum(1 for c in letters if "\u0400" <= c <= "\u04FF")
    return cyr / len(letters)


def _thesis_usable(thesis: str) -> bool:
    blob = " ".join(str(thesis or "").split())
    if len(blob) < 40 or len(blob) > _MAX_THESIS_CHARS:
        return False
    if _FEED_DUMP_RE.search(blob):
        return False
    return _cyrillic_ratio(blob) >= _MIN_CYRILLIC_RATIO


def _thesis_dedupe_key(thesis: str) -> str:
    lowered = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", " ", thesis.lower())
    return " ".join(lowered.split())[:100]


def _usable_items(items: list[dict]) -> list[dict]:
    return [it for it in items if _thesis_usable(str(it.get("thesis") or ""))]


def build_main_thesis(items: list[dict]) -> str:
    usable = _usable_items(items)
    if not usable:
        return "Ключевая тенденция периода не определена из-за недостатка проверенных данных на русском языке."
    top = sorted(usable, key=lambda x: x.get("significance_1_10", 0), reverse=True)[:3]
    heads = [str(it.get("thesis") or "").strip() for it in top]
    if not heads:
        return "Ключевая тенденция периода не определена из-за недостатка проверенных данных на русском языке."
    return f"Основная динамика периода формируется вокруг событий: {'; '.join(heads[:2])}."


def build_rf_conclusion(items: list[dict], main_thesis: str) -> str:
    high = [it for it in items if int(it.get("significance_1_10", 0)) >= 7]
    if not high:
        return (
            f"{main_thesis} Для интересов Российской Федерации это означает необходимость дополнительной "
            "верификации внешних сигналов перед формированием устойчивых выводов."
        )
    return (
        f"{main_thesis} Для интересов Российской Федерации это указывает на сохранение высокого уровня "
        "внешнеполитической и военно-стратегической турбулентности, требующей постоянного мониторинга "
        "источников с повышенной достоверностью."
    )


def compose_body(items: list[dict]) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for it in sorted(_usable_items(items), key=lambda x: x.get("significance_1_10", 0), reverse=True):
        thesis = str(it.get("thesis") or "").strip()
        key = _thesis_dedupe_key(thesis)
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"- {thesis}")
    return "\n".join(lines)


def main() -> None:
    payload = load_news_assessments()
    items = payload.get("news_assessments", [])
    report_type = payload.get("report_type", "daily")
    main_thesis = build_main_thesis(items)
    rf_conclusion = build_rf_conclusion(items, main_thesis)
    draft = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "report_type": report_type,
        "title": "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
        "publication_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "main_thesis": main_thesis,
        "body_bullets": compose_body(items),
        "rf_conclusion": rf_conclusion,
        "global_trends": ["Тренд формируется на основании агрегированных событий."] if report_type == "weekly_monday_0630" else [],
        "scenarios": [] if report_type != "weekly_monday_0630" else [{"title": "Базовый сценарий", "probability_percent": 60}],
        "editorial_notes": payload.get("source_availability_report", {}).get("note", ""),
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    DIGEST_DRAFT_FILE.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "draft_path": str(DIGEST_DRAFT_FILE)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
