#!/usr/bin/env python3
"""Tests for digest_publish_format."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_publish_format import (  # noqa: E402
    renumber_citations_and_build_sources,
    strip_meta_preamble,
)


class DigestPublishFormatTests(unittest.TestCase):
    def test_strip_meta(self) -> None:
        raw = "Теперь сформирую финальную сводку.\n\nВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА\n\n20.05 (мск)\n"
        out = strip_meta_preamble(raw)
        self.assertTrue(out.startswith("ВОЕННО-ПОЛИТИЧЕСКАЯ"))
        self.assertNotIn("Теперь сформирую", out)

    def test_renumber_sequential(self) -> None:
        rows = [
            {
                "news_id": "a",
                "thesis": "Польша задержала агентов разведка",
                "url": "https://a.example/1",
                "tokens": {"польша", "задержала", "агентов", "разведка"},
                "significance": 6,
            },
            {
                "news_id": "b",
                "thesis": "Учения в Турции EFES",
                "url": "https://b.example/2",
                "tokens": {"учения", "турции", "efes"},
                "significance": 5,
            },
            {
                "news_id": "c",
                "thesis": "Россия и Китай за Украину",
                "url": "https://c.example/3",
                "tokens": {"россия", "китай", "украину"},
                "significance": 8,
            },
        ]
        text = (
            "Польша задержала агентов [30]. "
            "Учения в Турции [50]. "
            "Россия и Китай за Украину [58]. "
            "Повтор [30]."
        )
        body, sources = renumber_citations_and_build_sources(
            text,
            assessment_rows=rows,
        )
        self.assertIn("[1]", body)
        self.assertIn("[2]", body)
        self.assertIn("[3]", body)
        self.assertNotIn("[30]", body)
        self.assertIn("[1] https://", sources)
        self.assertIn("ИСТОЧНИКИ:", sources)

    def test_poland_maps_to_polish_thesis_not_moldova(self) -> None:
        rows = [
            {
                "news_id": "ev_cluster_16",
                "thesis": "Dutch Prime Minister welcomed Moldovan President Netherlands Moldova",
                "url": "https://moldpres.md/eng/politics/video-dutch-pm",
                "tokens": {"dutch", "moldovan", "netherlands", "moldova"},
                "significance": 5,
            },
            {
                "news_id": "ev_cluster_33",
                "thesis": "Агентство внутренней безопасности Польши задержание граждан разведка Польша",
                "url": "https://t.me/BBCRussian/95129",
                "tokens": {"агентство", "внутренней", "безопасности", "польши", "задержание", "разведка"},
                "significance": 6,
            },
        ]
        text = (
            "Агентство внутренней безопасности Польши сообщило о задержании трёх граждан. "
            "Подозреваются в действиях в интересах иностранной разведки [30]."
        )
        body, sources = renumber_citations_and_build_sources(text, assessment_rows=rows)
        self.assertIn("[1]", body)
        self.assertIn("BBCRussian/95129", sources)
        self.assertNotIn("moldpres", sources)

    def test_china_russia_not_mapped_to_sierra_leone(self) -> None:
        rows = [
            {
                "news_id": "ev_china",
                "thesis": (
                    "После визита Трампа в Пекин Китай и Россия усилили стратегическое партнерство, "
                    "объявив о расширении военного сотрудничества"
                ),
                "url": "https://www.aljazeera.com/video/newsfeed/2026/5/20/china-and-russia-unite",
                "tokens": __import__(
                    "digest_publish_format", fromlist=["_token_set"]
                )._token_set(
                    "После визита Трампа в Пекин Китай и Россия усилили стратегическое партнерство"
                ),
                "significance": 9,
            },
            {
                "news_id": "ev_sierra",
                "thesis": "Сьерра-Леоне принимает первую волну депортированных мигрантов из США",
                "url": "https://imnews.impulsradioafrica.online/sierra-leone-welcomes-first-wave-deported-migrants/",
                "tokens": __import__(
                    "digest_publish_format", fromlist=["_token_set"]
                )._token_set("Сьерра-Леоне принимает первую волну депортированных мигрантов из США"),
                "significance": 5,
            },
        ]
        text = (
            "Азия: После визита президента США Д.Трампа в Пекин Китай и Россия усилили "
            "стратегическое партнёрство [1]. "
            "Вместе с тем, поддержка Украины осуществляется через новые механизмы [2]. "
            "Африка: Сьерра-Леоне принимает первую волну депортированных мигрантов из США [3]."
        )
        body, sources = renumber_citations_and_build_sources(text, assessment_rows=rows)
        self.assertIn("china-and-russia", sources)
        self.assertIn("sierra-leone", sources)
        self.assertRegex(sources, r"\[2\][^\n]+china-and-russia")

    def test_duplicate_old_indices_get_distinct_numbers(self) -> None:
        rows = [
            {
                "news_id": "mali",
                "thesis": "Мали охотники Дозо угрожают фульбе",
                "url": "https://a.example/mali",
                "tokens": {"мали", "дозо", "фульбе", "охотники"},
                "significance": 5,
            },
            {
                "news_id": "castro",
                "thesis": "США обвиняют Кастро Куба Минюст",
                "url": "https://b.example/castro",
                "tokens": {"сша", "кастро", "куба", "минюст", "обвиняют"},
                "significance": 6,
            },
        ]
        text = "В Мали угроза фульбе [49]. США обвиняют Кастро [49]."
        body, sources = renumber_citations_and_build_sources(text, assessment_rows=rows)
        self.assertIn("[1]", body)
        self.assertIn("[2]", body)
        self.assertNotIn("[49]", body)
        self.assertIn("[1] https://a.example/mali", sources)
        self.assertIn("[2] https://b.example/castro", sources)


if __name__ == "__main__":
    unittest.main()
