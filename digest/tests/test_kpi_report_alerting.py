"""Тесты для kpi_report.py: расписание и запись отчёта без деградации."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


KPI_PATH = Path("/home/maksim/.hermes/digest/scripts/kpi_report.py")


def _load_module(tmpdir: Path):
    spec = importlib.util.spec_from_file_location("kpi_report", KPI_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    mod.CRON_JOBS = tmpdir / "jobs.json"
    mod.CRON_OUTPUT = tmpdir / "output"
    mod.FEEDBACK_STORE = tmpdir / "feedback.jsonl"
    mod.REPORT_FILE = tmpdir / "kpi_report.json"
    return mod


class KpiReportScheduleTests(unittest.TestCase):
    def test_report_has_no_degradation_section(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            kpi = _load_module(p)
            kpi.CRON_JOBS.write_text(
                json.dumps(
                    {
                        "jobs": [
                            {
                                "id": "j1",
                                "name": "Military Digest 06:30",
                            },
                            {
                                "id": "j2",
                                "name": "Military Digest 18:30",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (p / "output" / "j1").mkdir(parents=True)
            (p / "output" / "j2").mkdir(parents=True)
            old_argv = sys.argv[:]
            try:
                sys.argv = ["kpi_report.py", "--days", "7"]
                kpi.main()
            finally:
                sys.argv = old_argv
            report = json.loads(kpi.REPORT_FILE.read_text(encoding="utf-8"))
            self.assertNotIn("degradation", report)
            self.assertIn("kpi", report)
            self.assertIn("acceptance_snapshot", report)
            self.assertNotIn("no_consecutive_degradation", report["acceptance_snapshot"])


if __name__ == "__main__":
    unittest.main()
