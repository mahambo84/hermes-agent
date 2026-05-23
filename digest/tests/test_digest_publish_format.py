#!/usr/bin/env python3
"""Tests for digest_publish_format."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from digest_publish_format import (  # noqa: E402
    build_sources_block,
    renumber_citations_and_build_sources,
    strip_inline_citation_markers,
    strip_meta_preamble,
)


class DigestPublishFormatTests(unittest.TestCase):
    def test_strip_meta(self) -> None:
        raw = "Теперь сформирую финальную сводку.\n\nВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА\n\n20.05 (мск)\n"
        out = strip_meta_preamble(raw)
        self.assertTrue(out.startswith("ВОЕННО-ПОЛИТИЧЕСКАЯ"))
        self.assertNotIn("Теперь сформирую", out)

    def test_strip_inline_citations(self) -> None:
        text = "Китай и Россия усилили партнёрство [1]. Повтор [2]."
        out = strip_inline_citation_markers(text)
        self.assertNotIn("[1]", out)
        self.assertNotIn("[2]", out)
        self.assertIn("партнёрство", out)

    def test_sources_ordered_by_events_used(self) -> None:
        rows = [
            {
                "news_id": "ev_china",
                "thesis": "Китай и Россия партнёрство",
                "url": "https://www.aljazeera.com/china-russia",
                "tokens": {"китай", "россия"},
                "significance": 9,
            },
            {
                "news_id": "ev_sierra",
                "thesis": "Сьерра-Леоне мигранты",
                "url": "https://imnews.example/sierra-leone",
                "tokens": {"сьерра", "мигранты"},
                "significance": 5,
            },
        ]
        text = "Азия: Китай и Россия [1]. Африка: Сьерра-Леоне [2]."
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "digest" / "runtime"
            runtime.mkdir(parents=True)
            (runtime / "digest_assembled_latest.json").write_text(
                json.dumps({"status": "ok", "events_used": ["ev_china", "ev_sierra"]}),
                encoding="utf-8",
            )
            body, sources = renumber_citations_and_build_sources(
                text, assessment_rows=rows, hermes_home=root
            )
        self.assertNotIn("[1]", body)
        self.assertIn("china-russia", sources)
        self.assertIn("sierra-leone", sources)
        self.assertIn("ИСТОЧНИКИ:", sources)

    def test_build_sources_exclude_already_published_urls(self) -> None:
        rows = [
            {"news_id": "a", "thesis": "A", "url": "https://a.example/1", "tokens": set(), "significance": 9},
            {"news_id": "b", "thesis": "B", "url": "https://b.example/2", "tokens": set(), "significance": 8},
        ]
        sources = build_sources_block(
            assessment_rows=rows,
            events_used_order=["a", "b"],
            exclude_urls={"https://a.example/1"},
        )
        self.assertNotIn("https://a.example/1", sources)
        self.assertIn("https://b.example/2", sources)

    def test_build_sources_strict_events_used_only(self) -> None:
        rows = [
            {"news_id": "a", "thesis": "A", "url": "https://a.example/1", "tokens": set(), "significance": 9},
            {"news_id": "b", "thesis": "B", "url": "https://b.example/2", "tokens": set(), "significance": 8},
            {"news_id": "c", "thesis": "C", "url": "https://c.example/3", "tokens": set(), "significance": 1},
        ]
        sources = build_sources_block(assessment_rows=rows, events_used_order=["b"])
        self.assertIn("https://b.example/2", sources)
        self.assertNotIn("https://a.example/1", sources)
        self.assertNotIn("https://c.example/3", sources)
        self.assertEqual(sources.count("https://"), 1)

    def test_build_sources_without_body_markers(self) -> None:
        rows = [
            {
                "news_id": "a",
                "thesis": "Польша задержала агентов",
                "url": "https://a.example/1",
                "tokens": {"польша"},
                "significance": 6,
            },
            {
                "news_id": "b",
                "thesis": "Учения в Турции",
                "url": "https://b.example/2",
                "tokens": {"турции"},
                "significance": 5,
            },
        ]
        sources = build_sources_block(assessment_rows=rows)
        self.assertIn("[1] https://a.example/1", sources)
        self.assertIn("[2] https://b.example/2", sources)


if __name__ == "__main__":
    unittest.main()
