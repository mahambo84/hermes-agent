"""Тесты нормализации fetch_profile для web_render."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_SCRIPTS))

from aggregators._common import normalize_web_render_fetch_profile  # noqa: E402


class TestNormalizeWebRenderFetchProfile(unittest.TestCase):
    def test_browser_chromium_maps_to_stealth(self) -> None:
        self.assertEqual(
            normalize_web_render_fetch_profile("browser_chromium"),
            "playwright_stealth",
        )

    def test_valid_profile_unchanged(self) -> None:
        self.assertEqual(
            normalize_web_render_fetch_profile("flaresolverr"),
            "flaresolverr",
        )

    def test_unknown_defaults_to_stealth(self) -> None:
        self.assertEqual(
            normalize_web_render_fetch_profile("not_a_profile"),
            "playwright_stealth",
        )


if __name__ == "__main__":
    unittest.main()
