#!/usr/bin/env python3
from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

# * Один экземпляр ingest_queue на sys.path (importlib spec дублировал модуль).
for _mod in ("ingest_worker", "ingest_queue", "collect_sources"):
    sys.modules.pop(_mod, None)

import ingest_queue as iq  # noqa: E402
import ingest_worker as iw  # noqa: E402


def _fake_build_candidates(items: list, run_profile: dict) -> tuple[list, dict]:
    cands = []
    for it in items or []:
        link = str(it.get("link") or "")
        cands.append(
            {
                "candidate_id": f"cid_{link}",
                "title": it.get("title"),
                "body": it.get("body", ""),
                "source_url": link,
                "source_feed": it.get("feed"),
                "published_at": it.get("published_at"),
                "semantic_key": f"sk_{link}",
                "semantic_strength": 2,
                "fingerprint": f"fp_{link}",
                "source_role": "primary",
                "clickthrough_verified": False,
                "keyword_relevance_score": 1.0,
                "hybrid_relevance_score": 0.0,
            }
        )
    return cands, {
        "filtered_irrelevant": 0,
        "filtered_out_of_window": 0,
        "fulltext_extraction": {},
        "candidates_after_filters": len(cands),
        "window_hours": int(run_profile.get("window_hours", 48)),
    }


class IngestWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        os.environ["HERMES_DIGEST_INGEST_QUEUE"] = "1"
        os.environ["HERMES_DIGEST_INGEST_QUEUE_MODE"] = "worker"
        os.environ["HERMES_DIGEST_INGEST_BATCH"] = "5"
        os.environ["HERMES_DIGEST_INGEST_MAX_BATCHES"] = "10"

        iq.RUNTIME_DIR = root
        iq.INGEST_QUEUE_FILE = root / "ingest_queue.jsonl"
        iq.INGEST_STATE_FILE = root / "ingest_queue_state.json"
        iq.INGEST_STAGING_FILE = root / "ingest_staging_latest.jsonl"
        iq.INGEST_CANDIDATES_FILE = root / "ingest_candidates_latest.jsonl"
        iw.INGEST_STAGING_FILE = iq.INGEST_STAGING_FILE
        iw.INGEST_CANDIDATES_FILE = iq.INGEST_CANDIDATES_FILE

    def _patch_collect_sources(self) -> None:
        fake_cs = types.ModuleType("collect_sources")
        fake_cs.build_candidates_from_items = _fake_build_candidates
        fake_cs.normalize_text = lambda v: (v or "").strip() if isinstance(v, str) else str(v or "").strip()
        sys.modules["collect_sources"] = fake_cs

    def test_queue_row_to_rss_item(self) -> None:
        row = {
            "source_kind": "rss",
            "source_id": "feed_a",
            "item": {"title": "T", "link": "https://example.com/a", "body": "b"},
        }
        item = iw.queue_row_to_rss_item(row)
        self.assertIsNotNone(item)
        assert item is not None
        self.assertEqual(item["link"], "https://example.com/a")

    def test_queue_row_without_link_returns_none(self) -> None:
        row = {"source_kind": "rss", "item": {"title": "no link"}}
        self.assertIsNone(iw.queue_row_to_rss_item(row))

    def test_claim_and_finalize(self) -> None:
        iq.enqueue_items("rss", "f1", [{"title": "A", "link": "https://a.test/1"}])
        claim = iq.claim_pending_batch(max_items=5)
        self.assertEqual(claim["claimed"], 1)
        iq.finalize_claim(claim["claim_id"], claim["rows"], outcome="processed")
        stats = iq.queue_stats()
        self.assertEqual(stats["pending"], 0)
        self.assertEqual(stats["processed"], 1)

    def test_dedupe_skips_duplicate_links(self) -> None:
        existing = [{"link": "https://dup.test/x", "title": "old"}]
        new = [
            {"link": "https://dup.test/x", "title": "dup"},
            {"link": "https://dup.test/y", "title": "new"},
        ]
        unique, skipped = iw.dedupe_rss_items(new, existing)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(unique), 1)
        self.assertEqual(unique[0]["link"], "https://dup.test/y")

    def test_merge_candidates_dedup(self) -> None:
        a = [{"candidate_id": "same", "title": "1"}]
        b = [{"candidate_id": "same", "title": "2"}, {"candidate_id": "other", "title": "3"}]
        merged = iw.merge_candidates_dedup(a, b)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["title"], "1")

    def test_run_pass_multiple_batches(self) -> None:
        items = [{"title": f"T{i}", "link": f"https://batch.test/{i}"} for i in range(12)]
        iq.enqueue_items("rss", "bulk", items)
        self._patch_collect_sources()
        result = iw.run_ingest_worker_pass({"window_hours": 48, "report_type": "daily"})
        self.assertTrue(result.get("enabled"))
        self.assertGreaterEqual(result.get("batches", 0), 2)
        self.assertGreater(result.get("candidates_total", 0), 0)
        self.assertEqual(result.get("pending_left"), 0)
        self.assertTrue(iq.INGEST_STAGING_FILE.is_file())
        self.assertGreater(iq.INGEST_STAGING_FILE.stat().st_size, 0)
        self.assertTrue(iq.INGEST_CANDIDATES_FILE.is_file())
        self.assertGreater(iq.INGEST_CANDIDATES_FILE.stat().st_size, 0)

    def test_summarize_worker_result_omits_candidates(self) -> None:
        from datetime import datetime, timezone

        raw = {
            "enabled": True,
            "phase": "candidates_ready",
            "batches": 1,
            "candidates_total": 1,
            "candidates": [{"candidate_id": "x", "_published_dt": datetime.now(timezone.utc)}],
            "filter_metrics": {"filtered_irrelevant": 0},
            "pending_left": 0,
        }
        summary = iw.summarize_worker_result(raw)
        self.assertNotIn("candidates", summary)
        self.assertEqual(summary.get("candidates_total"), 1)
        self.assertEqual(summary.get("batches"), 1)

    def test_run_pass_skips_row_without_link_but_finalizes(self) -> None:
        iq.enqueue_items("rss", "f1", [{"title": "no", "link": ""}])
        self._patch_collect_sources()
        result = iw.run_ingest_worker_pass({"window_hours": 48, "report_type": "daily"})
        self.assertEqual(result.get("pending_left"), 0)
        self.assertEqual(result.get("candidates_total"), 0)


if __name__ == "__main__":
    unittest.main()
