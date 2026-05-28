#!/usr/bin/env python3
"""Tests for digest_coverage_gap_report."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_coverage_gap_report import build_gap_report  # noqa: E402


class DigestCoverageGapReportTests(unittest.TestCase):
    def test_missing_high_sig_listed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "evidence.json"
            assessments = root / "assessments.json"
            blocks = root / "blocks.json"
            evidence.write_text(
                json.dumps(
                    {
                        "events_total": 1,
                        "events": [{"event_id": "ev_a", "title": "A"}],
                    }
                ),
                encoding="utf-8",
            )
            assessments.write_text(
                json.dumps(
                    {
                        "news_assessments": [
                            {
                                "news_id": "ev_a",
                                "thesis": "Судан сталкивается с гуманитарным кризисом.",
                                "significance_1_10": 7,
                            },
                            {
                                "news_id": "ev_b",
                                "thesis": "Протесты в ЮАР.",
                                "significance_1_10": 7,
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            blocks.write_text(
                json.dumps(
                    {
                        "blocks": [
                            {
                                "id": "africa",
                                "events_used": ["ev_a"],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            report = build_gap_report(
                evidence_path=evidence,
                assessments_path=assessments,
                blocks_path=blocks,
            )
            self.assertEqual(report["used_in_digest"], 1)
            missing_ids = {r["news_id"] for r in report["missing_sig7_plus"]}
            self.assertIn("ev_b", missing_ids)


if __name__ == "__main__":
    unittest.main()
