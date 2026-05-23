"""Проверка, что канонический cron-скрипт и email-пайплайн согласованы по основным стадиям."""

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path("/home/maksim/.hermes")
DIGEST_COLLECT = ROOT / "scripts" / "digest_collect_sources.py"
RUN_PIPELINE = ROOT / "digest" / "scripts" / "run_digest_pipeline.py"


class DigestEntrypointParityTests(unittest.TestCase):
    def test_digest_collect_sources_core_sequence(self) -> None:
        text = DIGEST_COLLECT.read_text(encoding="utf-8")
        self.assertIn("collect_sources.py", text)
        self.assertIn("digest_pipeline_orchestrator.py", text)
        self.assertIn("digest_post_assemble", text)

    def test_run_digest_pipeline_keeps_orchestrator_by_default(self) -> None:
        text = RUN_PIPELINE.read_text(encoding="utf-8")
        self.assertIn("--no-multi-agent-pipeline", text)
        self.assertIn("run_multi_agent = not bool", text)
        self.assertIn("digest_pipeline_orchestrator.py", text)


if __name__ == "__main__":
    unittest.main()
