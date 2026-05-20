#!/usr/bin/env python3
"""Tests for historical kNN merge in vector clustering."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path("/home/maksim/.hermes/digest/scripts")))

VSPEC = importlib.util.spec_from_file_location(
    "vector_subagent",
    Path("/home/maksim/.hermes/digest/scripts/vector_subagent.py"),
)
vector_subagent = importlib.util.module_from_spec(VSPEC)
assert VSPEC and VSPEC.loader
sys.modules["vector_subagent"] = vector_subagent
VSPEC.loader.exec_module(vector_subagent)


class VectorHistoricalMergeTests(unittest.TestCase):
  def test_merge_marks_duplicate_from_historical(self) -> None:
    clustering = {
      "neighbors": {"ev_a": []},
      "duplicate_flags": {"ev_a": False},
    }
    historical = {
      "ev_a": [{"event_id": "ev_old", "similarity": 0.96, "historical": True}],
    }
    out = vector_subagent._merge_historical_neighbors(clustering, historical, threshold_dup=0.94)
    self.assertTrue(out["duplicate_flags"]["ev_a"])
    self.assertEqual(len(out["neighbors"]["ev_a"]), 1)


if __name__ == "__main__":
  unittest.main()
