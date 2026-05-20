#!/usr/bin/env python3
"""Unit tests for ingress per-source caps and global merge limit."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

INGRESS_PATH = Path("/home/maksim/.hermes/digest/scripts/ingress_policy.py")
COLLECT_PATH = Path("/home/maksim/.hermes/digest/scripts/collect_sources.py")

SPEC_I = importlib.util.spec_from_file_location("ingress_policy", INGRESS_PATH)
ingress_policy = importlib.util.module_from_spec(SPEC_I)
assert SPEC_I and SPEC_I.loader
sys.modules["ingress_policy"] = ingress_policy
SPEC_I.loader.exec_module(ingress_policy)

SPEC_C = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
collect_sources = importlib.util.module_from_spec(SPEC_C)
assert SPEC_C and SPEC_C.loader
sys.modules["collect_sources"] = collect_sources
SPEC_C.loader.exec_module(collect_sources)


class IngressQuotasTests(unittest.TestCase):
  def test_cap_preserves_multiple_sources_under_global_limit(self) -> None:
    catalog = []
    items = []
    for i in range(50):
      sid = f"src_{i:02d}"
      cls = "C1" if i < 5 else "C3"
      catalog.append({"id": sid, "source_class": cls, "class": cls, "name": sid})
      for j in range(6):
        items.append(
          {
            "source_id": sid,
            "link": f"https://example.com/{sid}/{j}",
            "title": f"ukraine conflict update {sid} {j}",
            "body": "military defense",
            "feed": f"https://feed.example/{sid}",
          }
        )
    policy = ingress_policy.IngressPolicy(
      max_merged_items_total=120,
      items_per_feed_by_class={"C1": 8, "C2": 5, "C3": 3, "C4": 3, "C5": 2},
    )
    index = ingress_policy.build_catalog_index(catalog)
    capped, metrics = ingress_policy.cap_and_rank_merged_items(
      items,
      index,
      policy,
      relevance_score_fn=collect_sources.relevance_score,
    )
    sources_in_cap = {ingress_policy._item_source_id(it, index) for it in capped}
    self.assertLessEqual(len(capped), 120)
    self.assertGreaterEqual(len(sources_in_cap), 10)
    self.assertGreater(metrics.get("dropped_by_global_cap", 0), 0)
    c1_present = sum(1 for sid in sources_in_cap if sid.startswith("src_0"))
    self.assertGreaterEqual(c1_present, 3)

  def test_merge_without_hard_60_truncation(self) -> None:
    rss = [{"link": f"https://a.com/{i}", "title": f"t{i}", "body": "x"} for i in range(80)]
    merged = collect_sources.merge_rss_and_telegram_news_items(rss, [])
    self.assertEqual(len(merged), 80)


if __name__ == "__main__":
  unittest.main()
