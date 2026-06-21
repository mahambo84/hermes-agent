import unittest
from datetime import datetime, timedelta

from config import ScoringWeights
from scoring import score_message


class FakeMessage:
    def __init__(self, **kwargs):
        self.text = kwargs.get("text")
        self.caption = kwargs.get("caption")
        self.media = kwargs.get("media")
        self.mentions = kwargs.get("mentions", [])
        self.views = kwargs.get("views", 0)
        self.forward_date = kwargs.get("forward_date")
        self.date = kwargs.get("date")


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now()
        self.weights = ScoringWeights()

    def test_recent_media_post_scores_higher_than_old_text_post(self):
        recent_media = FakeMessage(
            text="Короткий апдейт по теме",
            media=True,
            date=self.now - timedelta(minutes=20),
        )
        old_text = FakeMessage(
            text="Очень длинный текст " * 60,
            media=False,
            date=self.now - timedelta(days=5),
        )

        score_recent = score_message(
            recent_media,
            self.now,
            self.weights,
            include_views=False,
            is_supergroup=True,
            with_entities=True,
        )
        score_old = score_message(
            old_text,
            self.now,
            self.weights,
            include_views=False,
            is_supergroup=True,
            with_entities=True,
        )
        self.assertGreater(score_recent.total, score_old.total)

    def test_noise_penalty_for_single_word_reaction(self):
        short_reaction = FakeMessage(
            text="ок",
            date=self.now - timedelta(minutes=5),
        )
        score = score_message(
            short_reaction,
            self.now,
            self.weights,
            include_views=False,
            is_supergroup=False,
            with_entities=True,
        )
        self.assertGreater(score.penalties, 0.0)

    def test_views_are_optional(self):
        msg = FakeMessage(
            text="Пост с просмотрами",
            views=5000,
            date=self.now - timedelta(hours=1),
        )
        no_views = score_message(
            msg,
            self.now,
            self.weights,
            include_views=False,
            is_supergroup=False,
            with_entities=False,
        )
        with_views = score_message(
            msg,
            self.now,
            self.weights,
            include_views=True,
            is_supergroup=False,
            with_entities=False,
        )
        self.assertGreater(with_views.total, no_views.total)


if __name__ == "__main__":
    unittest.main()
