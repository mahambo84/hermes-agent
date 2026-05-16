#!/usr/bin/env python3
"""Cron script output truncation — unittest для CI без pytest."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

HERMES_AGENT = Path(__file__).resolve().parents[2] / "hermes-agent"
sys.path.insert(0, str(HERMES_AGENT))


class CronScriptOutputUnitTests(unittest.TestCase):
    def test_truncate_script_output_appends_marker(self) -> None:
        from cron.scheduler import _truncate_script_output

        text = "x" * 100
        out = _truncate_script_output(text, 50)
        self.assertGreater(len(out), 50)
        self.assertIn("[... script output truncated ...]", out)
        self.assertTrue(out.startswith("x" * 50))

    def test_build_job_prompt_truncates_script_output(self) -> None:
        from cron.jobs import create_job
        from cron.scheduler import _build_job_prompt

        prev = os.environ.get("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS")
        os.environ["HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS"] = "1000"
        try:
            job = create_job(prompt="Analyze", schedule="every 1h", script="fake.py")
            huge = "A" * 5000
            prompt = _build_job_prompt(job, prerun_script=(True, huge))
            self.assertIn("[... script output truncated ...]", prompt)
            self.assertNotIn(huge, prompt)
        finally:
            if prev is None:
                os.environ.pop("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS", None)
            else:
                os.environ["HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS"] = prev


if __name__ == "__main__":
    unittest.main()
