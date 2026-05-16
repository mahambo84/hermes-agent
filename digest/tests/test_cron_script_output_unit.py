#!/usr/bin/env python3
"""Cron script output truncation — unittest для CI без pytest."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERMES_AGENT = Path(__file__).resolve().parents[2] / "hermes-agent"
sys.path.insert(0, str(HERMES_AGENT))


def _patch_cron_jobs_home(hermes_home: Path) -> tuple[object, dict]:
    """Point cron.jobs storage at an isolated HERMES_HOME (no prod jobs.json writes)."""
    import cron.jobs as jobs_mod

    cron_dir = hermes_home / "cron"
    cron_dir.mkdir(parents=True, exist_ok=True)
    (cron_dir / "output").mkdir(parents=True, exist_ok=True)

    saved = {
        "HERMES_DIR": jobs_mod.HERMES_DIR,
        "CRON_DIR": jobs_mod.CRON_DIR,
        "JOBS_FILE": jobs_mod.JOBS_FILE,
        "OUTPUT_DIR": jobs_mod.OUTPUT_DIR,
    }
    jobs_mod.HERMES_DIR = hermes_home.resolve()
    jobs_mod.CRON_DIR = cron_dir
    jobs_mod.JOBS_FILE = cron_dir / "jobs.json"
    jobs_mod.OUTPUT_DIR = cron_dir / "output"
    return jobs_mod, saved


def _restore_cron_jobs_home(jobs_mod: object, saved: dict) -> None:
    for key, value in saved.items():
        setattr(jobs_mod, key, value)


class CronScriptOutputUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="hermes-cron-test-")
        self._hermes_home = Path(self._tmpdir) / ".hermes"
        self._prev_hermes_home = os.environ.get("HERMES_HOME")
        os.environ["HERMES_HOME"] = str(self._hermes_home)
        self._jobs_mod, self._jobs_saved = _patch_cron_jobs_home(self._hermes_home)

    def tearDown(self) -> None:
        _restore_cron_jobs_home(self._jobs_mod, self._jobs_saved)
        if self._prev_hermes_home is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = self._prev_hermes_home
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_truncate_script_output_appends_marker(self) -> None:
        from cron.scheduler import _truncate_script_output

        text = "x" * 100
        out = _truncate_script_output(text, 50)
        self.assertGreater(len(out), 50)
        self.assertIn("[... script output truncated ...]", out)
        self.assertTrue(out.startswith("x" * 50))

    def test_build_job_prompt_truncates_script_output(self) -> None:
        from cron.jobs import JOBS_FILE, create_job
        from cron.scheduler import _build_job_prompt

        self.assertIn(
            self._tmpdir,
            str(JOBS_FILE),
            "create_job must use isolated jobs.json under temp HERMES_HOME",
        )

        prev = os.environ.get("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS")
        os.environ["HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS"] = "1000"
        try:
            job = create_job(prompt="Analyze", schedule="every 1h", script="fake.py")
            huge = "A" * 5000
            prompt = _build_job_prompt(job, prerun_script=(True, huge))
            self.assertIn("[... script output truncated ...]", prompt)
            self.assertNotIn(huge, prompt)
            self.assertTrue(JOBS_FILE.exists())
        finally:
            if prev is None:
                os.environ.pop("HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS", None)
            else:
                os.environ["HERMES_CRON_MAX_SCRIPT_OUTPUT_CHARS"] = prev


if __name__ == "__main__":
    unittest.main()
