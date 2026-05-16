from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = Path("/home/maksim/.hermes/digest/scripts/editorial_gate.py")
SPEC = importlib.util.spec_from_file_location("editorial_gate", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {MODULE_PATH}")
editorial_gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(editorial_gate)


class EditorialGateExtendedTests(unittest.TestCase):
    def test_validate_availability_and_attribution_reports_blockers(self) -> None:
        payload = {
            "source_availability_report": {"overall_status": "partial"},
            "news_assessments": [{"news_id": "n1", "subject_mappings": [], "citations": []}],
        }
        result = editorial_gate.validate_availability_and_attribution(payload)
        self.assertTrue(result["blockers"])
        self.assertTrue(result["warnings"])


if __name__ == "__main__":
    unittest.main()
