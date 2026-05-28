#!/usr/bin/env python3
"""Run lint_style_rules against digest_style_rules.yaml."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


class LintStyleRulesTests(unittest.TestCase):
    def test_lint_exits_zero(self) -> None:
        script = Path(__file__).resolve().parents[1] / "scripts" / "lint_style_rules.py"
        proc = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
