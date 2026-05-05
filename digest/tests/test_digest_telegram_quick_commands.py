"""Проверка: в корневом config.yaml заданы quick_commands для алиаса /digest → /military-digest."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml


CONFIG = Path("/home/maksim/.hermes/config.yaml")


class DigestTelegramQuickCommandsTests(unittest.TestCase):
    def test_digest_alias_points_to_military_digest_skill(self) -> None:
        data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        qc = (data or {}).get("quick_commands") or {}
        self.assertIn("digest", qc, "ожидается quick_commands.digest в config.yaml")
        self.assertEqual(qc["digest"].get("type"), "alias")
        self.assertEqual(qc["digest"].get("target"), "/military-digest")
        self.assertIn("digest-now", qc)
        self.assertEqual(qc["digest-now"].get("type"), "alias")
        self.assertEqual(qc["digest-now"].get("target"), "/military-digest")


if __name__ == "__main__":
    unittest.main()
