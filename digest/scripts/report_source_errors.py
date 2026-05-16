#!/usr/bin/env python3
"""Отчёт по источникам со status=error в source_coverage_latest.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_COVERAGE = HERMES_HOME / "digest" / "runtime" / "source_coverage_latest.json"


def _error_bucket(last_error: str | None) -> str:
    err = (last_error or "").strip().lower()
    if not err:
        return "unknown"
    if "503" in err:
        return "http_503"
    if "502" in err:
        return "http_502"
    if "504" in err:
        return "http_504"
    if "404" in err:
        return "http_404"
    if "timeout" in err or "timed out" in err:
        return "timeout"
    if "403" in err:
        return "http_403"
    return err.split(":", 1)[0] if ":" in err else err[:48]


def build_report(coverage_path: Path, *, top_n: int = 30) -> dict:
    if not coverage_path.is_file():
        return {"ok": False, "error": f"missing {coverage_path}"}
    data = json.loads(coverage_path.read_text(encoding="utf-8"))
    sources = data.get("sources") if isinstance(data.get("sources"), list) else []
    errors = [s for s in sources if str(s.get("status") or "") == "error"]
    buckets = Counter(_error_bucket(s.get("last_error")) for s in errors)
    by_bucket: dict[str, list[dict]] = {}
    for src in errors:
        bucket = _error_bucket(src.get("last_error"))
        by_bucket.setdefault(bucket, []).append(
            {
                "source_id": src.get("source_id"),
                "source_name": src.get("source_name"),
                "last_error": src.get("last_error"),
                "in_digest": src.get("in_digest"),
            }
        )
    top_errors = sorted(
        errors,
        key=lambda s: (_error_bucket(s.get("last_error")), str(s.get("source_id") or "")),
    )[:top_n]
    return {
        "ok": True,
        "generated_at_utc": data.get("generated_at_utc"),
        "coverage_total": data.get("coverage_total"),
        "attempted_ratio": data.get("attempted_ratio"),
        "error_total": len(errors),
        "error_buckets": dict(buckets.most_common()),
        "top_errors": [
            {
                "source_id": s.get("source_id"),
                "source_name": s.get("source_name"),
                "last_error": s.get("last_error"),
                "bucket": _error_bucket(s.get("last_error")),
            }
            for s in top_errors
        ],
        "samples_by_bucket": {k: v[:5] for k, v in sorted(by_bucket.items())},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Отчёт по error-источникам source_coverage")
    parser.add_argument(
        "--coverage",
        type=Path,
        default=DEFAULT_COVERAGE,
        help="Путь к source_coverage_latest.json",
    )
    parser.add_argument("--top", type=int, default=30, help="Сколько error-источников в top_errors")
    parser.add_argument("--json", action="store_true", help="Печатать JSON (по умолчанию)")
    args = parser.parse_args()
    report = build_report(args.coverage, top_n=args.top)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
