r"""Smoke-тесты этапа A: парсинг sources.yaml, build_source_inventory, regex Telegram.

* Проверяем целостность плоского source_catalog (схема v5).
* Проверяем, что build_source_inventory корректно агрегирует группы из catalog.
* Проверяем, что regex tgme_widget_message и /s/{handle}/\d+ ловят сырьё.
"""
from __future__ import annotations

import importlib.util
import json
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml


SOURCES_YAML = Path("/home/maksim/.hermes/digest/sources.yaml")
COLLECT_PATH = Path("/home/maksim/.hermes/digest/scripts/collect_sources.py")

# * Загружаем модуль collect_sources для тестов.
SPEC = importlib.util.spec_from_file_location("collect_sources", COLLECT_PATH)
if SPEC is None or SPEC.loader is None:
    raise ImportError(f"Cannot load module spec from {COLLECT_PATH}")
collect_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collect_sources)


class SourcesYamlIntegrityTests(unittest.TestCase):
    """sources.yaml — единый источник правды, легаси удалено."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.data = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))

    def test_no_legacy_sources_block(self) -> None:
        self.assertNotIn("sources", self.data)

    def test_no_source_catalog_merged(self) -> None:
        self.assertNotIn("source_catalog_merged", self.data)

    def test_source_catalog_present_and_flat(self) -> None:
        catalog = self.data.get("source_catalog")
        self.assertIsInstance(catalog, list)
        # ! Minimum 40 sources — оставляем запас на естественную ротацию
        # (мёртвые handle удаляются скриптами, новые добавляются вручную).
        # Health-floor: 9 C1 + ~15 C2/C3 = ~25 — больше этого не должно
        # просесть без явного решения архитектора.
        self.assertGreaterEqual(len(catalog), 190)

    def test_no_duplicate_ids(self) -> None:
        ids = [e["id"] for e in self.data["source_catalog"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_metadata_matches_catalog(self) -> None:
        catalog = self.data["source_catalog"]
        meta = self.data["metadata"]
        self.assertEqual(meta["total_sources"], len(catalog))
        by_type = {}
        for entry in catalog:
            t = entry.get("type")
            by_type[t] = by_type.get(t, 0) + 1
        self.assertEqual(meta["by_type"]["rss"], by_type.get("rss", 0))
        self.assertEqual(meta["by_type"]["website"], by_type.get("website", 0))
        self.assertEqual(meta["by_type"]["telegram"], by_type.get("telegram", 0))
        self.assertEqual(meta["by_type"]["manual"], by_type.get("manual", 0))
        self.assertEqual(meta["by_type"].get("social_browser", 0), by_type.get("social_browser", 0))

    def test_no_duplicate_telegram_handles(self) -> None:
        handles: list[str] = []
        for entry in self.data["source_catalog"]:
            h = (entry.get("telegram_handle") or "").lstrip("@").lower()
            if not h and entry.get("url") and "t.me" in entry.get("url", ""):
                import re
                m = re.search(r"/s/([^/?]+)", entry["url"])
                h = m.group(1).lower() if m else ""
            if h:
                handles.append(h)
        self.assertEqual(len(handles), len(set(handles)))

    def test_source_roles_refs_exist(self) -> None:
        ids = {e["id"] for e in self.data["source_catalog"]}
        # ! aggregators ссылаются на отдельный блок.
        ids.add("newsnow")
        ids.add("dahab_pro")
        for role, items in (self.data.get("source_roles") or {}).items():
            for ref in items:
                self.assertIn(ref, ids, msg=f"broken ref in {role}: {ref}")

    def test_aggregators_block_present(self) -> None:
        agg = self.data.get("aggregators") or {}
        self.assertIn("newsnow", agg)
        self.assertIn("dahab_pro", agg)


class CollectSourcesShimTests(unittest.TestCase):
    """load_sources восстанавливает legacy sources.* shim из плоского каталога."""

    def test_load_sources_status_ok(self) -> None:
        loaded = collect_sources.load_sources()
        self.assertEqual(loaded["status"], "ok")
        self.assertGreater(len(loaded["catalog"]), 0)

    def test_load_sources_returns_shim(self) -> None:
        loaded = collect_sources.load_sources()
        sources = loaded["sources"]
        self.assertIn("rss", sources)
        self.assertIn("websites", sources)
        self.assertIn("telegram_open_channels", sources)
        self.assertIn("telegram_closed_channels", sources)
        self.assertIn("manual_intake", sources)
        self.assertIn("social_browser", sources)
        self.assertGreater(len(sources["rss"]["feeds"]), 0)
        self.assertGreater(len(sources["websites"]["urls"]), 0)
        self.assertGreater(len(sources["telegram_open_channels"]["channels"]), 0)
        self.assertGreaterEqual(len(sources["social_browser"]["urls"]), 35)


class BuildSourceInventoryTests(unittest.TestCase):
    """build_source_inventory считает группы из каталога, включая closed-telegram."""

    def test_inventory_groups_from_catalog(self) -> None:
        loaded = collect_sources.load_sources()
        inv = collect_sources.build_source_inventory(
            loaded["sources"], loaded["catalog"]
        )
        groups = inv["groups"]
        grouped = (
            groups["rss"]
            + groups["websites"]
            + groups["telegram_open_channels"]
            + groups["telegram_closed_channels"]
            + groups["manual_intake"]
            + groups.get("social_browser", 0)
            + groups.get("aggregator", 0)
        )
        self.assertEqual(grouped, inv["catalog_size"])
        self.assertEqual(inv["catalog_size"], len(loaded["catalog"]))

    def test_inventory_closed_telegram_matches_catalog(self) -> None:
        loaded = collect_sources.load_sources()
        inv = collect_sources.build_source_inventory(
            loaded["sources"], loaded["catalog"]
        )
        expected_closed = sum(
            1
            for entry in (loaded["catalog"] or [])
            if isinstance(entry, dict)
            and (entry.get("type") or "").lower() == "telegram"
            and entry.get("access_profile") == "auth_required"
        )
        self.assertEqual(
            inv["groups"]["telegram_closed_channels"],
            expected_closed,
        )


class TelegramRegexTests(unittest.TestCase):
    """Regex tgme_widget_message не должен искать литерал \\b."""

    def test_widget_class_match(self) -> None:
        html = b'<div class="tgme_widget_message foo">post1</div>'
        self.assertEqual(
            collect_sources.extract_telegram_items_count(html, "@rybar"), 1
        )

    def test_multiple_widget_matches(self) -> None:
        html = (
            b'<div class="tgme_widget_message a">x</div>'
            b'<div class="tgme_widget_message b">y</div>'
        )
        self.assertEqual(
            collect_sources.extract_telegram_items_count(html, "@rybar"), 2
        )

    def test_fallback_url_pattern(self) -> None:
        html = b"link /s/rybar/123 and /s/rybar/456 and /s/rybar/789"
        self.assertEqual(
            collect_sources.extract_telegram_items_count(html, "@rybar"), 3
        )

    def test_empty_input(self) -> None:
        self.assertEqual(
            collect_sources.extract_telegram_items_count(b"", "@rybar"), 0
        )


class TelegramHtmlExtractTests(unittest.TestCase):
    """Посты с витрины t.me попадают в формат RSS-item для evidence."""

    def test_parse_widget_wrap_extracts_link_title_time(self) -> None:
        html = (
            b'<div class="tgme_widget_message_wrap">'
            b'<a class="tgme_widget_message_date" href="https://t.me/s/rybar/999">'
            b'<time datetime="2025-01-02T03:04:05+00:00"></time></a>'
            b'<div class="tgme_widget_message_text js-message_text">Hello <b>world</b></div>'
            b"</div>"
        )
        items = collect_sources.parse_telegram_channel_html_items(
            html,
            "@rybar",
            "https://t.me/s/rybar",
            source_id="tg_rybar",
            limit=5,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["link"], "https://t.me/rybar/999")
        self.assertIn("Hello", items[0]["title"])
        self.assertEqual(items[0]["feed"], "https://t.me/s/rybar")
        self.assertEqual(items[0]["source_collector"], "telegram_tme_static")

    def test_merge_dedupes_by_link(self) -> None:
        rss = [{"title": "A", "link": "https://x/1", "published_at": "", "feed": "https://x/rss"}]
        tg = [
            {"title": "B", "link": "https://t.me/c/1", "published_at": "", "feed": "https://t.me/s/c"},
            {"title": "Dup", "link": "https://x/1", "published_at": "", "feed": "tg"},
        ]
        m = collect_sources.merge_rss_and_telegram_news_items(rss, tg)
        links = {x["link"].lower() for x in m}
        self.assertIn("https://x/1", links)
        self.assertIn("https://t.me/c/1", links)
        self.assertEqual(len(m), 2)


class SourceUrlResolutionTests(unittest.TestCase):
    """resolve_source_url и каталог без относительных path для не-manual источников."""

    def test_resolve_source_url_joins_base(self) -> None:
        out = collect_sources.resolve_source_url(
            "/component/obrss/agency",
            "https://www.ecofinagency.com",
        )
        self.assertEqual(out, "https://www.ecofinagency.com/component/obrss/agency")

    def test_resolve_source_url_keeps_absolute(self) -> None:
        url = "https://example.com/feed.xml"
        self.assertEqual(collect_sources.resolve_source_url(url, "https://base.example"), url)

    def test_catalog_urls_are_absolute_or_manual(self) -> None:
        data = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))
        catalog = data.get("source_catalog") or []
        bad: list[str] = []
        for entry in catalog:
            if not isinstance(entry, dict):
                continue
            etype = (entry.get("type") or "").lower()
            if etype == "manual":
                continue
            norm = collect_sources.normalize_catalog_entry(entry)
            url = norm.get("url") or ""
            if not url.startswith(("http://", "https://")):
                bad.append(entry.get("id") or "?")
        self.assertEqual(bad, [], msg=f"non-absolute urls: {bad}")

    def test_collect_catalog_gap_handles_invalid_url(self) -> None:
        catalog = [
            {
                "id": "bad_relative",
                "url": "/only/path",
                "type": "rss",
                "collection_mode": "rss",
            }
        ]
        snap = collect_sources.collect_catalog_gap_snapshot(catalog, {}, budget_sec=5.0)
        self.assertGreaterEqual(snap.get("checked", 0), 1)
        row = snap["per_source"][0]
        self.assertEqual(row.get("status"), "error")
        self.assertIn(row.get("error"), ("invalid_url_scheme",))


class TgYurasumyCatalogTests(unittest.TestCase):
    """* Канал tg_yurasumy из каталога попадает в shim telegram_open_channels."""

    def test_yurasumy_in_open_channels_shim(self) -> None:
        loaded = collect_sources.load_sources()
        self.assertEqual(loaded["status"], "ok")
        chs = (loaded["sources"].get("telegram_open_channels") or {}).get("channels") or []
        by_id = {c.get("id"): c for c in chs if isinstance(c, dict)}
        self.assertIn("tg_yurasumy", by_id)
        self.assertEqual(by_id["tg_yurasumy"].get("telegram_handle"), "@yurasumy")

    def test_yurasumy_in_flat_catalog(self) -> None:
        data = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))
        catalog = data.get("source_catalog") or []
        entry = next((e for e in catalog if e.get("id") == "tg_yurasumy"), None)
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertEqual(entry.get("type"), "telegram")
        self.assertIn("yurasumy", (entry.get("url") or "").lower())


class CronStdoutSummaryTests(unittest.TestCase):
    """* Cron stdout не должен раздувать промпт полными телами источников."""

    def test_build_cron_stdout_summary_strips_heavy_items(self) -> None:
        heavy_items = [
            {"title": "x" * 5000, "link": f"https://example.com/{i}", "body": "y" * 8000}
            for i in range(40)
        ]
        payload = {
            "run_context": {"report_type": "daily", "source_window_hours": 48},
            "source_snapshots": {
                "rss": {"status": "ok", "items": heavy_items, "feeds_ok": 10},
                "telegram": {
                    "status": "ok",
                    "items": heavy_items[:5],
                    "per_source": [{"source_id": "tg_x", "items": heavy_items[:3]}],
                },
            },
            "evidence_table": {"events_total": 3, "events_preview": []},
        }
        summary = collect_sources.build_cron_stdout_summary(payload)
        dumped = json.dumps(summary, ensure_ascii=False)
        self.assertLess(len(dumped), 50_000)
        self.assertNotIn("y" * 8000, dumped)
        self.assertIn("runtime_artifacts", summary)
        self.assertIn("items_total", summary["source_snapshots"]["rss"])

    def test_cron_stdout_summary_ingest_worker_phase(self) -> None:
        payload = {
            "run_context": {"report_type": "daily", "source_window_hours": 48},
            "ingest_queue": {
                "phase": "candidates_ready",
                "batches": 3,
                "candidates_total": 42,
                "pending_left": 0,
            },
            "source_snapshots": {"rss": {"status": "ok", "items_total": 10}},
            "evidence_table": {"events_total": 5, "events_preview": []},
        }
        summary = collect_sources.build_cron_stdout_summary(payload)
        note = summary.get("cron_stdout_note", "")
        self.assertIn("candidates=42", note)
        self.assertLess(len(json.dumps(summary, ensure_ascii=False)), 50_000)

    def test_cron_stdout_serializes_datetime_in_ingest_queue(self) -> None:
        """Регрессия: candidates с _published_dt не должны ломать json.dumps cron summary."""
        payload = {
            "run_context": {"report_type": "daily", "source_window_hours": 48},
            "ingest_queue": {
                "phase": "candidates_ready",
                "batches": 2,
                "candidates_total": 1,
                "pending_left": 0,
                "candidates": [
                    {
                        "candidate_id": "regression",
                        "_published_dt": datetime.now(timezone.utc),
                    }
                ],
            },
            "evidence_table": {"events_total": 1, "events_preview": []},
        }
        summary = collect_sources.build_cron_stdout_summary(payload)
        self.assertNotIn("candidates", summary.get("ingest_queue", {}))
        dumped = json.dumps(summary, ensure_ascii=False, default=collect_sources._json_default)
        self.assertIn("candidates_ready", dumped)

    def test_compact_ingest_queue_strips_candidates_key(self) -> None:
        iq = {"phase": "candidates_ready", "candidates": [{"x": 1}], "batches": 1}
        compact = collect_sources._compact_ingest_queue_for_cron(iq)
        self.assertNotIn("candidates", compact)
        self.assertEqual(compact.get("batches"), 1)


class TgYurasumyLivePreviewTests(unittest.TestCase):
    """* Живая витрина t.me/s/yurasumy содержит разметку, которую парсит collect_sources."""

    def test_yurasumy_preview_has_parseable_posts(self) -> None:
        req = urllib.request.Request(
            "https://t.me/s/yurasumy",
            headers={"User-Agent": "HermesDigestSmoke/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                body = resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self.skipTest(f"сеть или t.me недоступны: {exc}")
        n = collect_sources.extract_telegram_items_count(body, "@yurasumy")
        self.assertGreater(
            n,
            0,
            msg="на публичной витрине нет tgme_widget_message и нет ссылок /s/yurasumy/<id>",
        )


if __name__ == "__main__":
    unittest.main()
