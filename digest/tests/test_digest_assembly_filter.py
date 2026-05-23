#!/usr/bin/env python3
"""Tests for digest assembly cascade helpers."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_assembly_cascade import assembly_cascade_enabled  # noqa: E402
from digest_hermes_delegation import filter_approved_assessments  # noqa: E402


class DigestAssemblyFilterTests(unittest.TestCase):
    def test_filter_approved_skips_strict_rejected(self) -> None:
        long_thesis = (
            "По данным открытых источников, на линии фронта зафиксированы новые обстрелы "
            "и уточнения по последствиям для инфраструктуры."
        )
        items = [
            {"event_id": "a", "thesis": long_thesis, "pipeline_meta": {}},
            {
                "event_id": "b",
                "thesis": long_thesis + " Дополнительный контекст для второго события.",
                "pipeline_meta": {"strict_rejected": True},
            },
            {"event_id": "c", "thesis": "", "pipeline_meta": {}},
        ]
        out = filter_approved_assessments(items)
        self.assertEqual([x["event_id"] for x in out], ["a"])

    def test_assembly_enabled_for_hermes_delegate_default(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "DIGEST_ASSEMBLY_CASCADE"}
        env["DIGEST_PIPELINE_BACKEND"] = "hermes_delegate"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(assembly_cascade_enabled())

    def test_assembly_disabled_explicit(self) -> None:
        with mock.patch.dict(os.environ, {"DIGEST_ASSEMBLY_CASCADE": "0"}, clear=False):
            self.assertFalse(assembly_cascade_enabled())


if __name__ == "__main__":
    unittest.main()
