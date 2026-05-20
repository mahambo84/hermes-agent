"""Все точки входа дайджеста используют operational sources_operational_full.yaml."""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path

HERMES = Path("/home/maksim/.hermes")
SOURCES = HERMES / "digest" / "sources_operational_full.yaml"


class DigestEntrypointsCatalogTests(unittest.TestCase):
    def test_apply_collect_env_points_to_full_catalog(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "digest_collect_env",
            HERMES / "digest" / "scripts" / "digest_collect_env.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        path = mod.apply_collect_env("daily_full", mode="daily")
        self.assertEqual(path.resolve(), SOURCES.resolve())
        self.assertEqual(os.environ.get("HERMES_DIGEST_SOURCES_FILE"), str(SOURCES))

    def test_collect_sources_respects_env_override(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "collect_sources",
            HERMES / "digest" / "scripts" / "collect_sources.py",
        )
        cs = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(cs)
        os.environ["HERMES_DIGEST_SOURCES_FILE"] = str(SOURCES)
        loaded = cs.load_sources()
        self.assertEqual(loaded["status"], "ok")
        self.assertGreaterEqual(len(loaded["catalog"]), 110)
        types = {(e.get("type") or "").lower() for e in loaded["catalog"]}
        self.assertNotIn("website", types)


if __name__ == "__main__":
    unittest.main()
