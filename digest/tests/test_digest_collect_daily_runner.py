"""Tests for digest_collect_daily_runner orchestrator gate."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import sys

_SCRIPTS_PARENT = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(_SCRIPTS_PARENT) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_PARENT))

from digest_collect_daily_runner import (  # noqa: E402
    _find_resumable_run_id,
    orchestrator_completed_ok,
    run_daily_slot,
)


class OrchestratorCompletedOkTests(unittest.TestCase):
    def test_stale_diagnostics_ignored_when_since_monotonic_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            diag = runtime / "pipeline_diagnostics_latest.json"
            diag.write_text(
                json.dumps({"events_done": 11, "alerts": []}),
                encoding="utf-8",
            )
            time.sleep(0.05)
            orch_started = time.time()
            with patch(
                "digest_collect_daily_runner._RUNTIME",
                runtime,
            ):
                self.assertFalse(orchestrator_completed_ok(since_epoch=orch_started))

    def test_fresh_diagnostics_accepted_after_since_epoch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            diag = runtime / "pipeline_diagnostics_latest.json"
            started = time.time()
            diag.write_text(
                json.dumps(
                    {
                        "events_done": 3,
                        "alerts": [],
                        "finished_at_utc": "2026-05-18T18:00:00+00:00",
                    }
                ),
                encoding="utf-8",
            )
            with patch(
                "digest_collect_daily_runner._RUNTIME",
                runtime,
            ):
                self.assertTrue(orchestrator_completed_ok(since_epoch=started))

    def test_merge_skipped_fails_even_with_events_done(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            diag = runtime / "pipeline_diagnostics_latest.json"
            diag.write_text(
                json.dumps(
                    {
                        "events_done": 5,
                        "alerts": ["merge_skipped_no_completed_items"],
                    }
                ),
                encoding="utf-8",
            )
            with patch(
                "digest_collect_daily_runner._RUNTIME",
                runtime,
            ):
                self.assertFalse(orchestrator_completed_ok())


class FindResumableRunIdTests(unittest.TestCase):
    def test_explicit_resume_env(self) -> None:
        with patch.dict(os.environ, {"DIGEST_PIPELINE_RESUME_RUN_ID": "run-abc"}, clear=False):
            self.assertEqual(_find_resumable_run_id(), "run-abc")

    def test_finds_pending_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            run_dir = runtime / "pipeline" / "20260518T120000Z_test"
            run_dir.mkdir(parents=True)
            (run_dir / "manifest.json").write_text(
                json.dumps({"item_status": {"e1": "done", "e2": "pending"}}),
                encoding="utf-8",
            )
            env = {"HERMES_DIGEST_ORCHESTRATOR_RESUME": "1"}
            with patch.dict(os.environ, env, clear=False):
                with patch("digest_collect_daily_runner._RUNTIME", runtime):
                    self.assertEqual(_find_resumable_run_id(), "20260518T120000Z_test")


class RunDailySlotLockTests(unittest.TestCase):
    def test_returns_locked_exit_when_lock_held(self) -> None:
        from contextlib import contextmanager

        digest_scripts = Path(__file__).resolve().parent.parent / "scripts"
        if str(digest_scripts) not in sys.path:
            sys.path.insert(0, str(digest_scripts))

        @contextmanager
        def locked_ctx(_mode=None):
            yield False

        import digest_pipeline_lock as dpl  # noqa: WPS433

        with patch.object(dpl, "acquire_pipeline_lock", locked_ctx):
            with patch.object(
                dpl,
                "format_locked_message",
                return_value="## DIGEST_PIPELINE_LOCKED",
            ):
                rc = run_daily_slot("test")

        self.assertEqual(rc, dpl.EXIT_LOCKED)


if __name__ == "__main__":
    unittest.main()
