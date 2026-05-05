"""Тесты для honcho_observations.py — формирование observations и dry-run пуша."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


HO_PATH = Path("/home/maksim/.hermes/digest/scripts/honcho_observations.py")


def _load_module():
    spec = importlib.util.spec_from_file_location("honcho_observations", HO_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class SummarizeHealthTests(unittest.TestCase):
    """summarize_health группирует items по recommendation."""

    def test_empty_health(self) -> None:
        ho = _load_module()
        summary = ho.summarize_health({})
        for k in ("ok", "needs_vpn", "needs_render", "handle_fix", "broken"):
            self.assertEqual(summary[k], [])

    def test_groups_by_recommendation(self) -> None:
        ho = _load_module()
        health = {
            "items": [
                {"id": "rss_a", "recommendation": "ok"},
                {"id": "site_b", "recommendation": "vpn_first"},
                {"id": "site_c", "recommendation": "retry_with_render"},
                {"id": "tg_d", "recommendation": "handle_resolve", "suggested_handle": "@correct"},
                {"id": "rss_e", "recommendation": "disable_or_replace"},
            ]
        }
        summary = ho.summarize_health(health)
        self.assertEqual(summary["ok"], ["rss_a"])
        self.assertEqual(summary["needs_vpn"], ["site_b"])
        self.assertEqual(summary["needs_render"], ["site_c"])
        self.assertEqual(summary["handle_fix"], [{"id": "tg_d", "suggested_handle": "@correct"}])
        self.assertEqual(summary["broken"], ["rss_e"])

    def test_supports_results_alias(self) -> None:
        ho = _load_module()
        health = {"results": [{"id": "x", "recommendation": "ok"}]}
        self.assertEqual(ho.summarize_health(health)["ok"], ["x"])


class ObservationBuilderTests(unittest.TestCase):
    """build_observations формирует декларативные наблюдения."""

    def test_observation_text_present(self) -> None:
        ho = _load_module()
        summary = {
            "ts": "2026-04-30T19:00:00+00:00",
            "ok": ["a", "b"],
            "needs_vpn": ["c"],
            "needs_render": [],
            "handle_fix": [{"id": "d", "suggested_handle": "@new"}],
            "broken": [],
        }
        obs = ho.build_observations(summary)
        self.assertTrue(any("ok=2" in line for line in obs))
        self.assertTrue(any("c" in line and "VPN" in line for line in obs))
        self.assertTrue(any("d→@new" in line for line in obs))


class PushDryRunTests(unittest.TestCase):
    """Dry-run возвращает payload без сети."""

    def test_dry_run_skips_sdk(self) -> None:
        ho = _load_module()
        result = ho.push_to_honcho(["obs"], ["deg"], dry_run=True)
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["messages"], 2)


if __name__ == "__main__":
    unittest.main()
