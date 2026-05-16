from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/collect_sources.py")
SPEC = importlib.util.spec_from_file_location("collect_sources", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
collect_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collect_sources)


class VectorThresholdControlTests(unittest.TestCase):
    def test_thresholds_update_on_high_duplicate_rate(self) -> None:
        state = {
            "canary_started_at": "2026-04-27T00:00:00+00:00",
            "canary_days": 5,
            "threshold_dup": 0.94,
            "threshold_update": 0.86,
            "runs": 0,
        }
        vector_stage = {
            "ok": True,
            "clustering": {
                "neighbors": {"a": [{"event_id": "b", "similarity": 0.96}], "b": [{"event_id": "a", "similarity": 0.96}]},
                "duplicate_flags": {"a": True, "b": True},
            },
        }
        out = collect_sources.update_thresholds_from_real_stats(state, vector_stage, events_input=2)
        self.assertGreaterEqual(out["threshold_dup"], 0.94)
        self.assertLess(out["threshold_update"], out["threshold_dup"])


if __name__ == "__main__":
    unittest.main()
