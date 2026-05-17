# -*- coding: utf-8 -*-
"""Регрессия: cron stdout summary сериализуется при datetime в nested payload."""

from __future__ import annotations

import importlib.util
import json
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path


COLLECT_PATH = Path("/home/maksim/.hermes/digest/scripts/collect_sources.py")
SPEC = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {COLLECT_PATH}")
collect_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collect_sources)


class CronStdoutJsonSerializableTests(unittest.TestCase):
    def test_nested_datetime_in_summary_fields(self) -> None:
        now = datetime(2026, 5, 16, 2, 30, tzinfo=timezone.utc)
        payload = {
            "run_context": {
                "report_type": "daily",
                "started_at": now,
                "nested": {"published": now, "day": date(2026, 5, 16)},
            },
            "evidence_table": {
                "events_total": 2,
                "events_preview": [{"at": now, "score": Decimal("1.25")}],
            },
            "ingest_queue": {"phase": "audit_only", "note": "test"},
        }
        sanitized = collect_sources.sanitize_for_json(payload)
        summary = collect_sources.build_cron_stdout_summary(sanitized)
        dumped = json.dumps(summary, ensure_ascii=False, default=collect_sources._json_default)
        self.assertIn("2026-05-16", dumped)
        self.assertNotIn("Decimal", dumped)

    def test_sanitize_for_json_handles_unknown_via_str(self) -> None:
        class Opaque:
            def __str__(self) -> str:
                return "opaque-value"

        out = collect_sources.sanitize_for_json({"x": Opaque()})
        self.assertEqual(out["x"], "opaque-value")


if __name__ == "__main__":
    unittest.main()
