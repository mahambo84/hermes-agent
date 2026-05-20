"""Tests for ingress-level seen URL index."""

from __future__ import annotations

import json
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

import ingress_seen as ins  # noqa: E402


class IngressSeenTests(unittest.TestCase):
    def test_skip_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"HERMES_INGRESS_SKIP_SEEN": "0"}, clear=False):
            self.assertFalse(ins.skip_seen_enabled())
            self.assertFalse(ins.is_seen("https://example.com/a"))

    def test_is_seen_within_ttl(self) -> None:
        now = datetime.now(timezone.utc)
        index = {
            ins.normalize_url("https://example.com/a"): {
                "last_seen_at": now.isoformat(),
                "title": "Title",
            }
        }
        with patch.dict(os.environ, {"HERMES_INGRESS_SKIP_SEEN": "1"}, clear=False):
            self.assertTrue(
                ins.is_seen("https://example.com/a", index=index, now=now + timedelta(hours=1))
            )

    def test_expired_not_seen(self) -> None:
        now = datetime.now(timezone.utc)
        old = now - timedelta(hours=20)
        index = {
            ins.normalize_url("https://example.com/a"): {
                "last_seen_at": old.isoformat(),
            }
        }
        with patch.dict(os.environ, {"HERMES_INGRESS_SKIP_SEEN": "1"}, clear=False):
            self.assertFalse(ins.is_seen("https://example.com/a", index=index, now=now))

    def test_significant_update_newer_published_at(self) -> None:
        meta = {
            "published_at": "2026-05-18T10:00:00+00:00",
            "title": "Old",
            "last_seen_at": "2026-05-18T12:00:00+00:00",
        }
        self.assertTrue(
            ins.is_significant_update(
                meta,
                published_at="2026-05-18T15:00:00+00:00",
                title="Old",
            )
        )
        index = {ins.normalize_url("https://x/y"): meta}
        with patch.dict(os.environ, {"HERMES_INGRESS_SKIP_SEEN": "1"}, clear=False):
            self.assertFalse(
                ins.is_seen(
                    "https://x/y",
                    published_at="2026-05-18T15:00:00+00:00",
                    title="Old",
                    index=index,
                )
            )

    def test_filter_items_by_seen(self) -> None:
        now = datetime.now(timezone.utc)
        index = {
            ins.normalize_url("https://seen.example/item"): {
                "last_seen_at": now.isoformat(),
            }
        }
        items = [
            {"link": "https://seen.example/item", "title": "A"},
            {"link": "https://new.example/item", "title": "B"},
        ]
        with patch.dict(os.environ, {"HERMES_INGRESS_SKIP_SEEN": "1"}, clear=False):
            kept, skipped = ins.filter_items_by_seen(items, index=index)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["link"], "https://new.example/item")

    def test_load_seen_index_merges_event_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            runtime = home / "digest" / "runtime"
            runtime.mkdir(parents=True)
            cache = {
                "seen_fingerprints": {
                    "fp1": {
                        "source_url": "https://cache.example/a",
                        "last_seen_at": "2026-05-18T10:00:00+00:00",
                        "title": "From cache",
                    }
                }
            }
            (runtime / "event_cache.json").write_text(json.dumps(cache), encoding="utf-8")
            with patch.object(ins, "HERMES_HOME", home):
                with patch.object(ins, "RUNTIME_DIR", runtime):
                    with patch.object(ins, "CACHE_FILE", runtime / "event_cache.json"):
                        with patch.object(ins, "SEEN_URLS_FILE", runtime / "ingress_seen_urls.json"):
                            index = ins.load_seen_index()
            self.assertIn(ins.normalize_url("https://cache.example/a"), index)


if __name__ == "__main__":
    unittest.main()
