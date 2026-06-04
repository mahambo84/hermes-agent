#!/usr/bin/env python3
"""Smoke tests for quality rollout v12 rollback and reporting."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from quality_rollout_env import (  # noqa: E402
    _load_env_file,
    apply_baseline,
    apply_collect_rollout_defaults,
)
from quality_rollout_report import build_report  # noqa: E402


class QualityRolloutEnvTests(unittest.TestCase):
    def test_baseline_file_loads(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config" / "quality_rollout_baseline.env"
        data = _load_env_file(path)
        self.assertEqual(data.get("DIGEST_QUALITY_ROLLOUT_ACTIVE"), "0")
        self.assertEqual(data.get("DIGEST_QUALITY_RAG_SEVERITY"), "warn")

    def test_apply_baseline_resets_rollout(self) -> None:
        os.environ["DIGEST_QUALITY_ROLLOUT_ACTIVE"] = "1"
        apply_baseline(override=True)
        self.assertEqual(os.environ.get("DIGEST_QUALITY_ROLLOUT_ACTIVE"), "0")

    def test_collect_defaults_without_rollout(self) -> None:
        os.environ.pop("DIGEST_QUALITY_ROLLOUT_ACTIVE", None)
        apply_collect_rollout_defaults()
        self.assertIn(os.environ.get("DIGEST_QUALITY_ROLLOUT_ACTIVE", "0"), ("0", ""))


    def test_phase2_env_file_loads(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config" / "quality_rollout_v12_phase2.env"
        data = _load_env_file(path)
        self.assertEqual(data.get("DIGEST_QUALITY_ROLLOUT_PHASE"), "2")
        self.assertEqual(data.get("DIGEST_BLOCKS_ASSEMBLY_MODE"), "llm")


class QualityRolloutReportTests(unittest.TestCase):
    def test_build_report_minimal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            blocks = Path(td) / "blocks.json"
            assess = Path(td) / "assess.json"
            blocks.write_text(
                json.dumps(
                    {
                        "composition_rules_version": "v11",
                        "blocks": [{"id": "africa", "digest_text": "Тест " * 30}],
                        "rag_alerts": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            assess.write_text(json.dumps({"news_assessments": []}), encoding="utf-8")
            report = build_report(
                assessments_path=assess,
                blocks_path=blocks,
                run_diagnostics=False,
            )
            self.assertIn(report.get("status"), ("ok", "blocked"))
            self.assertIn("rollback", report)


if __name__ == "__main__":
    unittest.main()
