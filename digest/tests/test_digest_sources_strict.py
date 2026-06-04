#!/usr/bin/env python3
"""Strict sources: base id resolve, paragraph bindings, Japan Times regression."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from digest_content_quality import (  # noqa: E402
    apply_block_paragraph_bindings,
    assessment_base_id,
    block_first_paragraph_source_overlap,
    expand_events_used,
)
from digest_publish_format import (  # noqa: E402
    _order_rows_for_sources,
    resolve_source_rows_for_order,
    sources_strict_enabled,
)


class TestAssessmentBaseId(unittest.TestCase):
    def test_variant_suffix_stripped(self) -> None:
        self.assertEqual(
            assessment_base_id("ev_44c0f497bbed1d22__v0"),
            "ev_44c0f497bbed1d22",
        )


class TestResolveSourceRowsForOrder(unittest.TestCase):
    def test_base_id_resolves_pipeline_row(self) -> None:
        base = "ev_44c0f497bbed1d22"
        ukr_url = (
            "https://www.ukrinform.net/rubric-polytics/4129297-"
            "china-slams-japans-decision.html"
        )
        rows = [
            {
                "news_id": base,
                "url": ukr_url,
                "thesis": "Китай осудил решение Японии направить военных в миссию НАТО.",
                "tokens": set(),
                "significance": 7,
            }
        ]
        with patch.dict(os.environ, {"DIGEST_SOURCES_STRICT_RESOLVE_BASE": "1"}, clear=False):
            ordered = resolve_source_rows_for_order([f"{base}__v0"], rows)
        self.assertEqual(len(ordered), 1)
        self.assertEqual(ordered[0]["url"], ukr_url)
        self.assertEqual(ordered[0]["news_id"], f"{base}__v0")

    def test_strict_order_skips_rest_fallback(self) -> None:
        order = ["ev_only__v0"]
        rows = [
            {
                "news_id": "ev_other",
                "url": "https://www.japantimes.co.jp/news/2026/05/30/world/pope/",
                "thesis": "Папа римский встретился с делегацией.",
                "tokens": {"папа", "римский"},
                "significance": 9,
            }
        ]
        body = "Китай и Япония обменялись резкими заявлениями по миссии НАТО в поддержку Украины."
        with patch.dict(os.environ, {"DIGEST_SOURCES_STRICT": "1"}, clear=False):
            ordered = _order_rows_for_sources(
                rows,
                order,
                body=body,
                strict_order_only=True,
            )
        self.assertEqual(ordered, [])


class TestParagraphBindings(unittest.TestCase):
    def test_bindings_narrow_events_used(self) -> None:
        ev_china = {
            "news_id": "ev_44c0f497bbed1d22__v0",
            "thesis": "Китай осудил решение Японии направить военных в миссию НАТО.",
            "citations": [
                {"source_url": "https://www.ukrinform.net/rubric-polytics/4129297.html"}
            ],
        }
        ev_pope = {
            "news_id": "ev_pope",
            "thesis": "Папа римский принял делегацию.",
            "citations": [{"source_url": "https://www.japantimes.co.jp/pope/"}],
        }
        block = {
            "digest_text": (
                "Китай осудил решение Японии направить военный контингент в миссию НАТО "
                "по поддержке Украины."
            ),
            "events_used": ["ev_44c0f497bbed1d22__v0", "ev_pope"],
        }
        apply_block_paragraph_bindings(block, [ev_china, ev_pope])
        bindings = block.get("paragraph_bindings") or []
        self.assertEqual(len(bindings), 1)
        self.assertIn("ukrinform", bindings[0]["source_url"])
        self.assertTrue(block_first_paragraph_source_overlap(block))

    def test_expand_skips_variants_when_strict(self) -> None:
        ev = {
            "news_id": "ev_a",
            "variant_news_ids": ["ev_b", "ev_c"],
        }
        with patch.dict(os.environ, {"DIGEST_SOURCES_STRICT": "1"}, clear=False):
            out = expand_events_used(["ev_a"], [ev])
        self.assertEqual(out, ["ev_a"])


class TestJapanTimesRegression(unittest.TestCase):
    def test_china_japan_body_must_not_match_pope_row(self) -> None:
        body = (
            "Китай резко осудил планы Японии направить военных в рамках миссии НАТО "
            "по поддержке Украины."
        )
        rows = [
            {
                "news_id": "ev_pope",
                "url": "https://www.japantimes.co.jp/news/2026/05/30/world/pope-visit/",
                "thesis": "Папа римский провёл встречу с делегацией.",
                "tokens": {"папа", "римский", "делегац"},
            },
            {
                "news_id": "ev_china__v0",
                "url": "https://www.ukrinform.net/rubric-polytics/4129297.html",
                "thesis": "Китай осудил решение Японии по НАТО.",
                "tokens": {"китай", "япон", "нато", "осудил"},
            },
        ]
        with patch.dict(
            os.environ,
            {"DIGEST_SOURCES_STRICT": "1", "DIGEST_SOURCES_RELEVANCE_CHECK": "1"},
            clear=False,
        ):
            ordered = resolve_source_rows_for_order(["ev_china__v0"], rows)
        self.assertEqual(len(ordered), 1)
        self.assertIn("ukrinform", ordered[0]["url"])
        self.assertNotIn("japantimes", ordered[0]["url"])


if __name__ == "__main__":
    unittest.main()
