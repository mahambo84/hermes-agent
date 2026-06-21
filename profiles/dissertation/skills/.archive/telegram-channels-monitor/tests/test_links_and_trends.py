import tempfile
import unittest
from pathlib import Path

from collector import build_post_url
from trend_store import TrendStore


class TestLinksAndTrends(unittest.TestCase):
    def test_build_post_url_for_public_channel(self):
        self.assertEqual(
            build_post_url("example_channel", 123),
            "https://t.me/example_channel/123",
        )

    def test_build_post_url_unavailable(self):
        self.assertIsNone(build_post_url("", 123))
        self.assertIsNone(build_post_url("example_channel", None))

    def test_trend_delta_and_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp) / "topic_trends.json"
            store = TrendStore.load(store_path)
            self.assertEqual(store.trend_delta("технологии", 2), 2)

            store.save_counts({"технологии": 5, "авто": 2})
            loaded = TrendStore.load(store_path)
            self.assertEqual(loaded.trend_delta("технологии", 8), 3)
            self.assertEqual(loaded.trend_delta("авто", 1), -1)


if __name__ == "__main__":
    unittest.main()
