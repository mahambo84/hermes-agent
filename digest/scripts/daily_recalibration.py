#!/usr/bin/env python3
"""
Ежедневная перекалибровка качества:
- политика доверия источников: режим flat (без promote/penalize)
- веса факторов значимости
- частотные лимиты устойчивых выражений
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


FEEDBACK_STORE = Path("/home/maksim/.hermes/digest/runtime/feedback_store.jsonl")
OUTPUT_FILE = Path("/home/maksim/.hermes/digest/runtime/recalibration_state.json")


def load_feedback_last_day() -> list[dict]:
    if not FEEDBACK_STORE.exists():
        return []
    threshold = datetime.now(timezone.utc) - timedelta(days=1)
    rows: list[dict] = []
    for line in FEEDBACK_STORE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        ts = datetime.fromisoformat(item["submitted_at"])
        if ts >= threshold:
            rows.append(item)
    return rows


def recalc(feedback_rows: list[dict]) -> dict:
    ratings = Counter(row["rating_button"] for row in feedback_rows)
    total = sum(ratings.values())
    denominator = total if total > 0 else 1

    share_exact = ratings.get("точно", 0) / denominator
    share_partial = ratings.get("частично", 0) / denominator
    share_rework = ratings.get("доработать", 0) / denominator

    # MVP-логика: если много "доработать", усиливаем вес факторов риска и терминологии.
    significance_weights = {
        "escalation_risk": round(0.30 + 0.05 * share_rework, 3),
        "military_movements": round(0.25 + 0.03 * share_rework, 3),
        "impact_on_rf": round(0.20 + 0.04 * share_partial, 3),
        "energy_logistics_impact": round(0.15 - 0.02 * share_exact, 3),
        "diplomatic_decisions": round(0.10 - 0.01 * share_exact, 3),
    }

    phrase_frequency_limits = {
        "max_same_connective_per_paragraph": 1 if share_rework < 0.4 else 0,
        "max_repeated_template_in_report": 2 if share_exact > 0.6 else 1,
    }

    source_trust_policy = {
        "mode": "flat",
        "seed_equal_trust": True,
        "promote_on_verified_hits": False,
        "penalize_on_false_or_conflicting_claims": False,
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "feedback_summary": {
            "total": total,
            "ratings": dict(ratings),
            "share_exact": round(share_exact, 3),
            "share_partial": round(share_partial, 3),
            "share_rework": round(share_rework, 3),
        },
        "updated_controls": {
            "significance_weights": significance_weights,
            "phrase_frequency_limits": phrase_frequency_limits,
            "source_trust_policy": source_trust_policy,
        },
    }


def main() -> None:
    rows = load_feedback_last_day()
    result = recalc(rows)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
