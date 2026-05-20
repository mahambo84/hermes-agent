"""Tests for website listing HTML hash cache."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import sys

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import website_page_cache as wpc  # noqa: E402


class WebsitePageCacheTests(unittest.TestCase):
    def test_cache_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"HERMES_WEBSITE_PAGE_CACHE": "0"}, clear=False):
            self.assertFalse(wpc.cache_enabled())
            self.assertIsNone(wpc.lookup_cached_items("https://x", b"<html></html>"))

    def test_store_and_lookup_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cache_path = home / "digest" / "runtime" / "website_page_cache.json"
            with patch.object(wpc, "HERMES_HOME", home):
                with patch.object(wpc, "CACHE_FILE", cache_path):
                    with patch.dict(os.environ, {"HERMES_WEBSITE_PAGE_CACHE": "1"}, clear=False):
                        body = b"<html><body>same</body></html>"
                        items = [{"title": "A", "link": "https://x/a"}]
                        wpc.store_cached_items("https://site.example", body, items)
                        hit = wpc.lookup_cached_items("https://site.example", body)
            self.assertEqual(hit, items)

    def test_lookup_miss_on_hash_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cache_path = home / "digest" / "runtime" / "website_page_cache.json"
            with patch.object(wpc, "HERMES_HOME", home):
                with patch.object(wpc, "CACHE_FILE", cache_path):
                    with patch.dict(os.environ, {"HERMES_WEBSITE_PAGE_CACHE": "1"}, clear=False):
                        wpc.store_cached_items("https://site.example", b"v1", [{"title": "A"}])
                        miss = wpc.lookup_cached_items("https://site.example", b"v2")
            self.assertIsNone(miss)


if __name__ == "__main__":
    unittest.main()
