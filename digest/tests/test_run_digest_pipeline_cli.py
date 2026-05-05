"""CLI: справка run_digest_pipeline и флаг отключения оркестратора."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path("/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py")


class RunDigestPipelineCliTests(unittest.TestCase):
    def test_help_lists_no_multi_agent_flag(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = (proc.stdout or "") + (proc.stderr or "")
        self.assertIn("--no-multi-agent-pipeline", out)
        self.assertIn("--mode", out)


if __name__ == "__main__":
    unittest.main()
