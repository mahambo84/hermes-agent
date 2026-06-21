import unittest
from dataclasses import replace
from pathlib import Path

from config import AnalyzerConfig, ScoringWeights
from smart_analyzer_final import DEFAULT_CHANNELS


class TestSmoke(unittest.TestCase):
    def test_default_channels_present(self):
        self.assertGreaterEqual(len(DEFAULT_CHANNELS), 1)

    def test_config_dataclass_construction(self):
        base = AnalyzerConfig(
            channels=[],
            all_subscriptions=False,
            history_limit=30,
            top_posts=5,
            min_score=4.0,
            safe_mode=True,
            include_views=False,
            with_entities=True,
            with_trend=True,
            max_age_hours=0.0,
            max_retries_per_chat=3,
            base_delay_sec=1.5,
            global_rpm=20,
            probe_limit=2,
            max_chats_per_run=0,
            trend_store_path=Path("/tmp/topic_trends.json"),
            session_file=Path("/tmp/session.session"),
            scoring=ScoringWeights(),
        )
        tuned = replace(base, history_limit=100, all_subscriptions=True)
        self.assertEqual(tuned.history_limit, 100)
        self.assertTrue(tuned.all_subscriptions)


if __name__ == "__main__":
    unittest.main()
