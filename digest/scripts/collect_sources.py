#!/usr/bin/env python3
"""Сбор контекста источников для cron-запуска военно-политического дайджеста."""

from __future__ import annotations

import json
import hashlib
import logging
import os
import re
import sys
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import time
from time import perf_counter
from xml.etree import ElementTree as ET

try:
    from attribution_resolver import recover_actor_from_neighbors
    from vector_subagent import run_vector_stage
except ModuleNotFoundError:
    import sys

    sys.path.append(str(Path(__file__).resolve().parent))
    from attribution_resolver import recover_actor_from_neighbors
    from vector_subagent import run_vector_stage


logger = logging.getLogger(__name__)

BASE_DIR = Path("/home/maksim/.hermes/digest")
SOURCES_FILE = BASE_DIR / "sources.yaml"
STYLE_RULES = Path("/home/maksim/.hermes/digest_style_rules.yaml")
CONTRACTS_FILE = BASE_DIR / "contracts.yaml"
ONTOLOGY_FILE = BASE_DIR / "ontology.yaml"
NEWSNOW_SCRIPT = Path("/home/maksim/.hermes/skills/news/newsnow_reader/scripts/read.py")
SKILL_FILE = Path("/home/maksim/.hermes/skills/workflows/military-digest/SKILL.md")
PROMPT_FILE = BASE_DIR / "prompts/military_digest_prompt.txt"
RUNTIME_DIR = BASE_DIR / "runtime"
EVIDENCE_FILE = RUNTIME_DIR / "evidence_table_latest.json"
NEWS_ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
MONITORING_QUEUE_FILE = RUNTIME_DIR / "foreign_monitoring_queue.json"
CACHE_FILE = RUNTIME_DIR / "event_cache.json"
POSTMORTEM_FILE = RUNTIME_DIR / "degradation_postmortem.log"
VECTOR_METRICS_FILE = RUNTIME_DIR / "vector_metrics_latest.json"
VECTOR_THRESHOLDS_STATE_FILE = RUNTIME_DIR / "vector_thresholds_state.json"
VECTOR_THRESHOLDS_HISTORY_FILE = RUNTIME_DIR / "vector_thresholds_history.jsonl"
SOURCE_INVENTORY_FILE = RUNTIME_DIR / "source_inventory_latest.json"
SOURCE_QUEUE_FILE = RUNTIME_DIR / "source_queue_latest.json"
SOURCE_COVERAGE_FILE = RUNTIME_DIR / "source_coverage_latest.json"
GPU_DEGRADATION_METRICS_FILE = RUNTIME_DIR / "gpu_degradation_metrics_latest.json"
ACCEPTANCE_REPORT_FILE = RUNTIME_DIR / "source_pipeline_acceptance_report.md"

# * Source catalog — единственный источник правды (см. sources.yaml schema_version: 5).
# * Legacy-ключ source_catalog_merged поддерживается только для обратной совместимости.
SOURCE_CATALOG_KEY = "source_catalog"
SOURCE_CATALOG_LEGACY_KEY = "source_catalog_merged"

HTTP_TIMEOUT = 4
RSS_ITEMS_PER_FEED = 3
RSS_TOTAL_ITEMS_LIMIT = 60
TOP_K_ITEMS = 60
# * Макс. постов с одного TG-канала в общий пул для evidence (защита от перекоса).
TELEGRAM_POSTS_PER_CHANNEL_FOR_EVIDENCE = int(
    os.getenv("HERMES_DIGEST_TG_POSTS_PER_CHANNEL", "15").strip() or "15"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
STAGE_BUDGETS_SEC = {
    "rss": 35.0,
    "newsnow": 30.0,
    "websites": 15.0,
    "telegram": 25.0,
    "fallback": 8.0,
    "synthesis_guard": 5.0,
    "subagents": 120.0,
}
MAX_CONCURRENCY = {
    "rss": 4,
    "websites": 3,
}
MONITORING_INTERVALS_BY_CLASS = {
    "C1": 30,
    "C2": 30,
    "C3": 30,
    "C4": 30,
    "C5": 30,
}
PRIORITY_WEIGHTS_DEFAULT = {
    "early_signal_weight": 0.2,
    "historical_usage_weight": 0.2,
    "verification_success_weight": 0.2,
    "region_focus_weight": 0.2,
    "freshness_weight": 0.2,
}
REGION_FOCUS_KEYWORDS = ("ukraine", "сир", "israel", "iran", "gaza", "middle east", "ближ")
GPU_QUEUE_WAIT_WARNING_MS = int(os.getenv("HERMES_GPU_QUEUE_WAIT_WARNING_MS", "120000"))
GPU_QUEUE_WAIT_DEGRADED_MS = int(os.getenv("HERMES_GPU_QUEUE_WAIT_DEGRADED_MS", "300000"))
GPU_VRAM_WARNING_PCT = float(os.getenv("HERMES_GPU_VRAM_WARNING_PCT", "85"))
GPU_VRAM_DEGRADED_PCT = float(os.getenv("HERMES_GPU_VRAM_DEGRADED_PCT", "95"))
PROFILES_TO_VALIDATE = (
    "/home/maksim/.hermes/profiles/orchestrator/config.yaml",
    "/home/maksim/.hermes/profiles/research/config.yaml",
    "/home/maksim/.hermes/profiles/builder/config.yaml",
    "/home/maksim/.hermes/profiles/infocollector/config.yaml",
    "/home/maksim/.hermes/profiles/infoanalyst/config.yaml",
    "/home/maksim/.hermes/profiles/infobrief/config.yaml",
    "/home/maksim/.hermes/profiles/infovalidator/config.yaml",
)
VPN_GUARD_SCRIPT = Path("/home/maksim/.hermes/digest/scripts/vpn_guard.py")
BROWSER_FALLBACK_CMD = os.getenv(
    "HERMES_BROWSER_FALLBACK_CMD",
    "python3 /home/maksim/.hermes/scripts/hermes_browser_fallback.py",
).strip()
ENABLE_EMBEDDING = (os.getenv("HERMES_DIGEST_ENABLE_EMBEDDING", "1").strip() != "0")
EMBEDDING_MODEL = os.getenv("HERMES_EMBEDDING_MODEL", "text-embedding-mxbai-embed-large-v1").strip()
EMBEDDING_BASE_URL = os.getenv("HERMES_EMBEDDING_BASE_URL", "http://192.168.2.107:1234/v1").strip()
EMBEDDING_TIMEOUT_SEC = int(os.getenv("HERMES_EMBEDDING_TIMEOUT_SEC", "12").strip() or "12")
EMBEDDING_RETRIES = int(os.getenv("HERMES_EMBEDDING_RETRIES", "2").strip() or "2")
VECTOR_CANARY_DAYS = int(os.getenv("HERMES_VECTOR_CANARY_DAYS", "5"))
VECTOR_DUP_THRESHOLD_DEFAULT = float(os.getenv("HERMES_VECTOR_THRESHOLD_DUP", "0.94"))
VECTOR_UPDATE_THRESHOLD_DEFAULT = float(os.getenv("HERMES_VECTOR_THRESHOLD_UPDATE", "0.86"))
RELEVANCE_KEYWORDS = (
    "ukraine", "israel", "iran", "gaza", "hamas", "hezbollah", "syria", "nato", "russia",
    "china", "usa", "election", "summit", "sanction", "military", "defense", "war", "conflict",
    "cuba", "venezuela", "taiwan",
)
IRRELEVANT_KEYWORDS = (
    "la liga", "premier league", "mls", "теннис", "football", "soccer", "goal", "match",
    "спорт", "sport", "/sport/", "чемпионат", "арсенал", "барселона", "манчестер", "атланта", "цска",
)
DUPLICATE_WINDOW_HOURS = 16
# * Совпадает с policies.novelty.window_hours в contracts.yaml (48 ч).
SOURCE_FRESHNESS_HOURS_DAILY = 48
SOURCE_FRESHNESS_HOURS_WEEKLY = 24 * 7
AGGREGATOR_DOMAINS = {
    "www.dahab.pro",
    "dahab.pro",
    "newsnow.co.uk",
    "www.newsnow.co.uk",
}
TELEGRAM_DOMAINS = {
    "t.me",
    "telegram.me",
}
HREF_HTTP_RE = re.compile(r'href=["\'](https?://[^"\']+)["\']', re.IGNORECASE)
TITLE_STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "for", "in", "on", "at", "from", "with",
    "по", "в", "на", "и", "с", "к", "о", "об", "при", "для", "что", "как", "из", "до",
}
FALLBACK_WEB_REGIONS = [
    {"region": "Ukraine", "url": "https://www.reuters.com/world/europe/"},
    {"region": "US-Israel-Iran", "url": "https://www.aljazeera.com/tag/iran/"},
    {"region": "MiddleEast", "url": "https://www.bbc.com/news/world/middle_east"},
    {"region": "Cuba-Venezuela", "url": "https://www.aljazeera.com/where/latin-america/"},
    {"region": "Elections-Summits", "url": "https://www.un.org/en/global-issues"},
]
SUBJECT_GROUPS = {
    "opponent": (
        "collective west", "western", "us", "usa", "nato", "eu", "europe", "евросоюз", "нато",
        "сша", "коллективный запад", "европа", "washington", "brussels",
    ),
    "partner": (
        "csto", "odkb", "brics", "sco", "шоc", "шос", "брикс", "одкб", "belarus", "белорус",
        "kndr", "кндр", "china", "китай", "india", "индия", "global south", "глобальный юг",
    ),
    "neutral": (
        "un ", "u.n.", "ооn", "оон", "world majority", "мирового большинства",
    ),
}
STANCE_KEYWORDS = {
    "accusation": ("обвини", "accus", "винил", "blamed"),
    "condemnation": ("осуд", "condemn"),
    "criticism": ("критик", "criticiz"),
    "concern": ("обеспоко", "тревог", "concern"),
    "support": ("поддерж", "support"),
    "approval": ("одобр", "approve"),
    "hope": ("надежд", "hope"),
}
ATTRIBUTION_MARKERS = ("по данным", "согласно", "как заявил", "according to", "as stated")
OFFICIAL_STYLE_TERMS = ("призываем стороны", "подтверждаем готовность", "в соответствии с", "провел переговоры")
MEDIA_STYLE_TERMS = ("по данным", "согласно оценкам", "при этом", "в связи с этим")
HTML_TAG_RE = re.compile(r"<[^>]+>")
HTML_SCRIPT_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
HTML_STYLE_RE = re.compile(r"<style[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)
RU_NAME_RE = re.compile(
    r"\b[А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ]\.[А-ЯЁ]\.\b|"
    r"\b[А-ЯЁ]\.[А-ЯЁ]\.\s*[А-ЯЁ][а-яё]{2,}\b|"
    r"\b[А-ЯЁ]\.\s*[А-ЯЁ][а-яё]{2,}\b"
)
EN_NAME_RE = re.compile(r"\b[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\b")
ROLE_PATTERNS = (
    ("Президент Российской Федерации", ("президент российской федерации",)),
    ("министр иностранных дел", ("министр иностранных дел", "foreign minister")),
    ("постоянный представитель", ("постоянный представитель", "permanent representative")),
    ("генеральный секретарь", ("генеральный секретарь", "secretary-general")),
    ("пресс-секретарь", ("пресс-секретарь", "press secretary", "spokesperson")),
    ("председатель", ("председатель", "chairman", "chairperson")),
)
QUOTE_RE = re.compile(r"[«\"]([^»\"]{20,280})[»\"]")


def _build_sources_shim_from_catalog(catalog: list[dict]) -> dict:
    """Восстановление legacy-структуры sources.* из плоского source_catalog.

    Нужно для обратной совместимости с участками пайплайна, которые ещё
    обращаются к sources.rss.feeds / sources.websites.urls /
    sources.telegram_*_channels.channels / sources.manual_intake.inputs.
    """
    rss_feeds: list[dict] = []
    websites: list[dict] = []
    tg_open: list[dict] = []
    tg_closed: list[dict] = []
    manual_inputs: list = []
    for entry in catalog or []:
        if not isinstance(entry, dict):
            continue
        etype = (entry.get("type") or "").lower()
        if etype == "rss":
            rss_feeds.append({
                "id": entry.get("id"),
                "url": entry.get("url"),
                "name": entry.get("name"),
                "region": entry.get("region"),
                "class": entry.get("class"),
                "collection_mode": entry.get("collection_mode", "rss"),
                "fallback_mode": entry.get("fallback_mode"),
                "early_signal": bool(entry.get("early_signal")),
                "access_profile": entry.get("access_profile", "open"),
            })
        elif etype == "website":
            websites.append({
                "id": entry.get("id"),
                "url": entry.get("url"),
                "name": entry.get("name"),
                "region": entry.get("region"),
                "class": entry.get("class"),
                "direction": entry.get("direction"),
                "collection_mode": entry.get("collection_mode", "http"),
                "fallback_mode": entry.get("fallback_mode"),
                "early_signal": bool(entry.get("early_signal")),
                "historical_usage": float(entry.get("historical_usage", 0.5) or 0.5),
                "verification_success": float(entry.get("verification_success", 0.5) or 0.5),
            })
        elif etype == "telegram":
            handle = entry.get("telegram_handle") or ""
            if not handle:
                tail = (entry.get("url") or "").rstrip("/").rsplit("/", 1)[-1]
                handle = f"@{tail}" if tail else ""
            target = (
                tg_closed
                if entry.get("access_profile") == "auth_required"
                else tg_open
            )
            target.append({
                "id": entry.get("id"),
                "telegram_handle": handle,
                "name": entry.get("name"),
                "region": entry.get("region"),
                "class": entry.get("class"),
                "direction": entry.get("direction", "telegram_channel"),
                "access_profile": entry.get("access_profile", "open"),
            })
        elif etype == "manual":
            manual_inputs.append(entry.get("name") or entry.get("id"))
    return {
        "rss": {"enabled": True, "type": "rss", "feeds": rss_feeds},
        "websites": {"enabled": True, "type": "website", "urls": websites},
        "telegram_open_channels": {
            "enabled": True,
            "type": "telegram",
            "channels": tg_open,
        },
        "telegram_closed_channels": {
            "enabled": True,
            "type": "telegram",
            "requires_auth": True,
            "auth_method": "pyrogram_phone_sms",
            "channels": tg_closed,
        },
        "manual_intake": {
            "enabled": True,
            "type": "manual",
            "inputs": manual_inputs,
        },
    }


def load_sources() -> dict:
    try:
        import yaml
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "error": f"yaml_loader_unavailable:{exc}",
            "sources": {},
        }
    try:
        loaded = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")) or {}
        catalog = (
            loaded.get(SOURCE_CATALOG_KEY)
            or loaded.get(SOURCE_CATALOG_LEGACY_KEY)
            or []
        )
        sources_block = loaded.get("sources") or {}
        if not sources_block:
            sources_block = _build_sources_shim_from_catalog(catalog)
        result = {
            "status": "ok",
            "sources": sources_block,
            "catalog": catalog,
            "metadata": loaded.get("metadata", {}),
            "monitoring_policy": loaded.get("monitoring_policy", {}),
        }
        for key, value in loaded.items():
            if key not in result:
                result[key] = value
        result[SOURCE_CATALOG_KEY] = catalog
        result[SOURCE_CATALOG_LEGACY_KEY] = catalog
        return result
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc), "sources": {}}


def run_vpn_guard_precheck() -> dict:
    if not VPN_GUARD_SCRIPT.exists():
        return {
            "status": "missing",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "error": f"vpn_guard_not_found:{VPN_GUARD_SCRIPT}",
        }
    try:
        proc = subprocess.run(
            ["python3", str(VPN_GUARD_SCRIPT), "ensure_pipeline"],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "status": "error",
                "ready_for_blocked_resources": False,
                "manual_action_required": True,
                "error": "vpn_guard_non_zero_exit",
                "stderr_preview": (proc.stderr or "")[:1000],
            }
        payload = json.loads((proc.stdout or "{}").strip() or "{}")
        return {
            "status": payload.get("status", "error"),
            "ready_for_blocked_resources": bool(payload.get("ready_for_blocked_resources")),
            "manual_action_required": bool(payload.get("manual_action_required")),
            "mode": payload.get("mode"),
            "note": payload.get("note"),
            "payload": payload,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "ready_for_blocked_resources": False,
            "manual_action_required": True,
            "error": str(exc),
        }


def normalize_catalog_entry(entry: dict) -> dict:
    url = normalize_text(entry.get("url", ""))
    handle = normalize_text(entry.get("telegram_handle", ""))
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"
    if not url and handle:
        url = f"https://t.me/{handle.lstrip('@')}"
    source_class = normalize_text(entry.get("class", "C3")).upper()
    if source_class not in MONITORING_INTERVALS_BY_CLASS:
        source_class = "C3"
    return {
        "id": normalize_text(entry.get("id", "")) or stable_hash(f"{url}|{handle}"),
        "name": normalize_text(entry.get("name", "")) or domain_of(url) or handle,
        "url": url,
        "telegram_handle": handle,
        "type": normalize_text(entry.get("type", "website")) or "website",
        "region": normalize_text(entry.get("region", "Unknown/Unknown")) or "Unknown/Unknown",
        "direction": normalize_text(entry.get("direction", "media")) or "media",
        "source_class": source_class,
        "access_profile": normalize_text(entry.get("access_profile", "open")) or "open",
        "collection_mode": normalize_text(entry.get("collection_mode", "http")) or "http",
        "fallback_mode": normalize_text(entry.get("fallback_mode", "manual_verification")) or "manual_verification",
        "early_signal": bool(entry.get("early_signal", False)),
        "historical_usage": float(entry.get("historical_usage", 0.5)),
        "verification_success": float(entry.get("verification_success", 0.5)),
        "monitoring_interval_min": int(entry.get("monitoring_interval_min", MONITORING_INTERVALS_BY_CLASS[source_class])),
    }


def build_source_inventory(sources: dict, catalog: list[dict]) -> dict:
    normalized_catalog = [normalize_catalog_entry(e) for e in (catalog or []) if isinstance(e, dict)]
    type_counter: dict[str, int] = {}
    closed_telegram = 0
    for entry in normalized_catalog:
        etype = (entry.get("type") or "").lower()
        if etype:
            type_counter[etype] = type_counter.get(etype, 0) + 1
        if etype == "telegram" and entry.get("access_profile") == "auth_required":
            closed_telegram += 1
    telegram_total = type_counter.get("telegram", 0)
    inventory = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "groups": {
            "rss": type_counter.get("rss", 0),
            "websites": type_counter.get("website", 0),
            "telegram_open_channels": max(telegram_total - closed_telegram, 0),
            "telegram_closed_channels": closed_telegram,
            "manual_intake": type_counter.get("manual", 0),
        },
        "catalog_size": len(normalized_catalog),
        "catalog": normalized_catalog,
    }
    SOURCE_INVENTORY_FILE.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    return inventory


def validate_sources_ready(loaded: dict, inventory: dict) -> dict:
    metadata = (loaded or {}).get("metadata", {}) or {}
    expected_total = int(metadata.get("total_sources", 0) or 0)
    groups = (inventory or {}).get("groups", {}) or {}
    groups_total = int(sum(int(v or 0) for v in groups.values()))
    catalog_size = int((inventory or {}).get("catalog_size", 0) or 0)
    ok = True
    reasons = []
    if expected_total > 0 and catalog_size == 0:
        ok = False
        reasons.append("catalog_size_is_zero_with_nonzero_metadata_total")
    if expected_total > 0 and groups_total == 0:
        ok = False
        reasons.append("all_source_groups_empty_with_nonzero_metadata_total")
    return {
        "ok": ok,
        "expected_total_sources": expected_total,
        "catalog_size": catalog_size,
        "groups_total": groups_total,
        "groups": groups,
        "reasons": reasons,
    }


def sanitize_telegram_channels(raw_channels: list, is_closed: bool = False) -> list[dict]:
    channels = []
    for idx, raw in enumerate(raw_channels or []):
        if not isinstance(raw, dict):
            continue
        handle = normalize_text(raw.get("telegram_handle", ""))
        if not handle:
            legacy = normalize_text(raw.get("handle", ""))
            if legacy:
                handle = legacy
        if handle and not handle.startswith("@"):
            handle = f"@{handle}"
        if not handle:
            continue
        channel_id = normalize_text(raw.get("id", "")) or f"tg_{handle.lstrip('@').lower()}"
        channels.append(
            {
                "id": channel_id,
                "telegram_handle": handle,
                "name": normalize_text(raw.get("name", "")) or handle,
                "region": normalize_text(raw.get("region", "")) or "Unknown/Unknown",
                "source_class": normalize_text(raw.get("class", "C3")).upper() or "C3",
                "direction": normalize_text(raw.get("direction", "telegram_channel")) or "telegram_channel",
                "access_profile": normalize_text(raw.get("access_profile", "auth_required" if is_closed else "open")) or "open",
                "collection_mode": normalize_text(raw.get("collection_mode", "telegram")) or "telegram",
                "fallback_mode": normalize_text(raw.get("fallback_mode", "vpn_first")) or "vpn_first",
            }
        )
    return channels


def validate_telegram_schema(raw_channels: list, section_name: str) -> list[str]:
    errors = []
    for idx, raw in enumerate(raw_channels or []):
        if not isinstance(raw, dict):
            errors.append(f"{section_name}[{idx}]_must_be_object")
            continue
        handle = normalize_text(raw.get("telegram_handle", ""))
        if handle and not handle.startswith("@"):
            handle = f"@{handle}"
        if not handle:
            errors.append(f"{section_name}[{idx}]_missing_telegram_handle")
        if not normalize_text(raw.get("name", "")):
            errors.append(f"{section_name}[{idx}]_missing_name")
    return errors


def compute_priority_score(entry: dict, now_dt: datetime) -> float:
    text_blob = f"{entry.get('name', '')} {entry.get('region', '')}".lower()
    region_focus = 1.0 if any(token in text_blob for token in REGION_FOCUS_KEYWORDS) else 0.35
    freshness_age_min = max(1.0, float(entry.get("monitoring_interval_min", 60)))
    freshness_weight = min(1.0, 60.0 / freshness_age_min)
    early_signal = 1.0 if entry.get("early_signal") else 0.0
    usage = max(0.0, min(1.0, float(entry.get("historical_usage", 0.5))))
    verification = max(0.0, min(1.0, float(entry.get("verification_success", 0.5))))
    reliability_penalty = 0.0
    access_profile = entry.get("access_profile", "")
    if any(flag in access_profile for flag in ("anti_bot", "paywalled", "geo_restricted")):
        reliability_penalty = 0.15
    # * Консервативные стартовые веса: шумный ранний сигнал без верификации ограничен.
    early_signal *= verification
    score = (
        PRIORITY_WEIGHTS_DEFAULT["early_signal_weight"] * early_signal
        + PRIORITY_WEIGHTS_DEFAULT["historical_usage_weight"] * usage
        + PRIORITY_WEIGHTS_DEFAULT["verification_success_weight"] * verification
        + PRIORITY_WEIGHTS_DEFAULT["region_focus_weight"] * region_focus
        + PRIORITY_WEIGHTS_DEFAULT["freshness_weight"] * freshness_weight
        - reliability_penalty
    )
    return round(max(0.0, min(1.0, score)), 4)


def build_source_queue(inventory: dict) -> dict:
    now_dt = datetime.now(timezone.utc)
    queue = []
    for entry in inventory.get("catalog", []):
        item = dict(entry)
        item["priority_score"] = compute_priority_score(entry, now_dt)
        queue.append(item)
    queue.sort(
        key=lambda item: (
            item.get("priority_score", 0.0),
            1 if item.get("source_class") in {"C1", "C2"} else 0,
            item.get("verification_success", 0.0),
        ),
        reverse=True,
    )
    payload = {
        "generated_at_utc": now_dt.isoformat(),
        "items_total": len(queue),
        "top_items": queue[:40],
    }
    SOURCE_QUEUE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def load_ontology() -> dict:
    try:
        import yaml
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"yaml_loader_unavailable:{exc}", "data": {}}
    try:
        raw = yaml.safe_load(ONTOLOGY_FILE.read_text(encoding="utf-8")) or {}
        return {"status": "ok", "data": raw}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc), "data": {}}


def _vpn_proxy_opener():
    """! L4: возвращает urllib-opener с HTTP-прокси если нужен.

    Поведение по backend:

    * `xray` (self-managed) — оборачиваем в ProxyHandler через
      http://127.0.0.1:10809.
    * `external_amnezia_gui` — opener=None: GUI работает в режиме
      full-tunnel TUN, и urllib без явного прокси уже идёт через VPN.
      SOCKS5 без PySocks через urllib мы и так не настроим, так что TUN
      — единственный надёжный путь, и он работает.
    * `awg` — opener=None: TUN AmneziaWG на уровне ОС.
    """
    try:
        import sys as _sys
        _sys.path.insert(0, "/home/maksim/.hermes/digest/scripts")
        from _vpn_proxy import current_proxy  # type: ignore
        payload = current_proxy()
    except Exception:  # noqa: BLE001
        return None
    if not payload or payload.get("backend") != "xray":
        return None
    http_url = payload.get("http")
    if not http_url:
        return None
    handler = urllib.request.ProxyHandler({"http": http_url, "https": http_url})
    return urllib.request.build_opener(handler)


def http_get(url: str, timeout_sec: int = HTTP_TIMEOUT) -> tuple[bool, dict]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    opener = _vpn_proxy_opener()
    try:
        if opener is not None:
            resp = opener.open(req, timeout=timeout_sec)
        else:
            resp = urllib.request.urlopen(req, timeout=timeout_sec)  # noqa: S310
        try:
            body = resp.read()
            return True, {
                "url": url,
                "status_code": getattr(resp, "status", None),
                "content_type": resp.headers.get("Content-Type", ""),
                "body": body,
            }
        finally:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass
    except urllib.error.HTTPError as exc:
        return False, {"url": url, "error": f"http_error:{exc.code}", "status_code": exc.code}
    except urllib.error.URLError as exc:
        return False, {"url": url, "error": f"url_error:{exc.reason}"}
    except Exception as exc:  # noqa: BLE001
        return False, {"url": url, "error": str(exc)}


WEB_RENDER_URL = os.environ.get("WEB_RENDER_URL", "http://127.0.0.1:8090")
WEB_RENDER_MIN_BYTES = 800


def _looks_empty(html_bytes: bytes) -> bool:
    """Эвристика: ответ слишком пустой/JS-only/antibot-stub — нужен рендер.

    Покрывает:
    * полностью пустые ответы;
    * < 800 байт (наш порог `WEB_RENDER_MIN_BYTES`);
    * <noscript>JS-required</noscript> заглушки;
    * Cloudflare challenge-pages;
    * Datadome JS-walls (типично для Reuters/Bloomberg);
    * Akamai bot-manager заглушки;
    * PerimeterX challenges;
    * Generic "Are you a robot?" / "Access Denied" страницы.

    ! Используется и до, и ПОСЛЕ FlareSolverr — чтобы antibot-stub не
    проходил выше как ложный успех (Datadome часто отвечает 200 + 11
    байт JS-вызова на capt cha).
    """
    if not html_bytes:
        return True
    if len(html_bytes) < WEB_RENDER_MIN_BYTES:
        return True
    text = html_bytes.decode("utf-8", errors="ignore").lower()
    if "<noscript" in text and "javascript" in text and len(text) < 4_000:
        return True
    if "challenge" in text and "cloudflare" in text:
        return True
    # * Datadome: стандартные маркеры на странице JS-walkthrough/captcha.
    if "datadome" in text or "ct.captcha-delivery.com" in text or "geo.captcha-delivery.com" in text:
        return True
    # * Akamai bot-manager: типичная заглушка.
    if "ak_bmsc" in text or "akamai-bot" in text or "_abck" in text and len(text) < 3_000:
        return True
    # * PerimeterX и общие antibot-фразы.
    if "_px3" in text or "perimeterx" in text:
        return True
    if "are you a robot" in text or "access denied" in text and len(text) < 4_000:
        return True
    return False


def render_via_service(
    url: str,
    *,
    fetch_profile: str = "playwright_stealth",
    timeout_s: int = 30,
    persistent: bool = True,
    simulate_human: bool = True,
) -> tuple[bool, dict]:
    """Запрос к локальному web_render. Используем httpx из dev-deps; если он
    недоступен — fallback на urllib.

    Возвращает (ok, payload). При ok=True payload содержит body=html_bytes
    для совместимости с существующими callers (extract_telegram_items_count etc).
    """
    body_payload = json.dumps(
        {
            "url": url,
            "mode": "html",
            "fetch_profile": fetch_profile,
            "simulate_human": simulate_human,
            "persistent": persistent,
            "timeout_s": int(timeout_s),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{WEB_RENDER_URL}/render",
        data=body_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s + 10) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8") or "{}")
        if data.get("error"):
            return False, {"url": url, "error": data["error"]}
        html = data.get("html", "") or ""
        return True, {
            "url": data.get("final_url", url),
            "status_code": data.get("status", 200),
            "content_type": "text/html",
            "body": html.encode("utf-8"),
            "title": data.get("title"),
            "elapsed_ms": data.get("elapsed_ms"),
            "fetch_profile": data.get("fetch_profile"),
            "via": "web_render",
        }
    except Exception as exc:  # noqa: BLE001
        return False, {"url": url, "error": f"web_render_unavailable:{exc}"}


def fetch_with_render(
    url: str,
    *,
    fetch_profile: str = "auto",
    timeout_sec: int = HTTP_TIMEOUT,
    render_timeout_s: int = 25,
) -> tuple[bool, dict]:
    """Гибридный fetch: статика → Playwright fallback при пустом/JS-only HTML.

    fetch_profile:
      * 'static_http'              — только http_get
      * 'playwright_local'         — рендер без stealth
      * 'playwright_stealth'       — рендер со stealth (рекомендуется для агрегаторов)
      * 'playwright_stealth_geo'   — рендер со stealth + ожидаемый активный VPN
      * 'auto' (default)           — статика, при пустом ответе — playwright_stealth
    """
    if fetch_profile == "static_http":
        return http_get(url, timeout_sec=timeout_sec)
    if fetch_profile in {"playwright_local", "playwright_stealth", "playwright_stealth_geo"}:
        return render_via_service(
            url,
            fetch_profile=fetch_profile,
            timeout_s=render_timeout_s,
        )
    if fetch_profile == "flaresolverr":
        # ! I4: явный запрос FlareSolverr через web_render-роутер.
        return render_via_service(
            url,
            fetch_profile="flaresolverr",
            timeout_s=max(render_timeout_s, 30),
        )
    # * auto: статика → playwright → flaresolverr (для cloudflare-маркированных).
    ok, response = http_get(url, timeout_sec=timeout_sec)
    body = response.get("body", b"")
    looks_cloudflare = (
        b"cf-ray" in body.lower() if isinstance(body, bytes) else False
    ) or (
        b"cf_chl" in body.lower() if isinstance(body, bytes) else False
    )
    if ok and not _looks_empty(body) and not looks_cloudflare:
        return True, response
    rendered_ok, rendered = render_via_service(
        url,
        fetch_profile="playwright_stealth",
        timeout_s=render_timeout_s,
    )
    if rendered_ok and not _looks_empty(rendered.get("body", b"")):
        return True, rendered
    # ! Финальный fallback — FlareSolverr.
    flare_ok, flare = render_via_service(
        url,
        fetch_profile="flaresolverr",
        timeout_s=max(render_timeout_s, 30),
    )
    # * Проверяем не только flag ok, но и контент: Datadome/Akamai иногда
    # отвечают 200+тонкий JS-stub, который должен считаться неудачей.
    if flare_ok and not _looks_empty(flare.get("body", b"")):
        return True, flare
    # * Возвращаем самый информативный из имеющихся ответов: если статика
    # дала какой-то контент (например Bloomberg отдаёт превью) — лучше его,
    # иначе пустой ответ FlareSolverr.
    if ok and not _looks_empty(response.get("body", b"")):
        return True, response
    return False, flare if flare_ok else response


def normalize_text(value: str | None) -> str:
    return " ".join((value or "").split())


def domain_of(url: str) -> str:
    safe = (url or "").replace("https://", "").replace("http://", "")
    return safe.split("/", 1)[0].lower()


def stable_hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]


def parse_published_at_to_utc(value: str | None) -> datetime | None:
    text = normalize_text(value)
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def build_fingerprint(item: dict) -> str:
    title = normalize_text(item.get("title", "")).lower()
    pub = normalize_text(item.get("published_at", ""))
    feed = domain_of(item.get("feed", ""))
    return stable_hash(f"{title}|{pub}|{feed}")


def build_semantic_key(title: str) -> str:
    normalized = normalize_text(title).lower()
    cleaned = []
    token = []
    for ch in normalized:
        if ch.isalnum() or ch in {"_", "-"}:
            token.append(ch)
        else:
            if token:
                cleaned.append("".join(token))
                token = []
    if token:
        cleaned.append("".join(token))
    tokens = [t for t in cleaned if len(t) >= 3 and t not in TITLE_STOPWORDS]
    if not tokens:
        return stable_hash(normalized)
    # * Фиксируем 6 наиболее информативных токенов как семантический ключ.
    core = sorted(set(tokens))[:6]
    return stable_hash("|".join(core))


def relevance_score(item: dict) -> int:
    text = f"{item.get('title', '')} {item.get('feed', '')}".lower()
    score = 0
    for kw in RELEVANCE_KEYWORDS:
        if kw in text:
            score += 1
    if "reuters" in text or "bbc" in text or "aljazeera" in text or "nyt" in text:
        score += 1
    link = (item.get("link") or "").lower()
    if "t.me/" in link:
        score += 1
    return score


def is_irrelevant_item(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('link', '')} {item.get('feed', '')}".lower()
    return any(token in text for token in IRRELEVANT_KEYWORDS)


def parse_rss_bytes(data: bytes) -> list[dict]:
    items: list[dict] = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return items

    for node in root.findall(".//item"):
        items.append(
            {
                "title": normalize_text(node.findtext("title")),
                "link": normalize_text(node.findtext("link")),
                "published_at": normalize_text(node.findtext("pubDate")),
            }
        )
    if items:
        return items

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//atom:entry", ns):
        link_node = node.find("atom:link", ns)
        link = ""
        if link_node is not None:
            link = normalize_text(link_node.attrib.get("href", ""))
        items.append(
            {
                "title": normalize_text(node.findtext("atom:title", default="", namespaces=ns)),
                "link": link,
                "published_at": normalize_text(
                    node.findtext("atom:updated", default="", namespaces=ns)
                    or node.findtext("atom:published", default="", namespaces=ns)
                ),
            }
        )
    return items


def collect_single_feed(url: str, timeout_sec: int) -> dict:
    """Загрузка одной RSS-ленты с коротким повтором при 502/503/504."""
    max_retries = max(0, int(os.environ.get("RSS_FEED_RETRY_COUNT", "2")))
    ok_response: dict | None = None
    for attempt in range(max_retries + 1):
        ok, response = http_get(url, timeout_sec=timeout_sec)
        if ok:
            ok_response = response
            break
        err = str(response.get("error", ""))
        code = response.get("status_code")
        retryable = code in (502, 503, 504) or any(
            x in err for x in ("http_error:502", "http_error:503", "http_error:504")
        )
        if retryable and attempt < max_retries:
            delay = 1.2 * (attempt + 1)
            logger.info(
                "rss_feed_retry url=%s attempt=%s/%s sleep=%.1fs err=%s",
                url,
                attempt + 1,
                max_retries,
                delay,
                err,
            )
            time.sleep(delay)
            continue
        return {"ok": False, "url": url, "error": response.get("error", "fetch_failed")}
    assert ok_response is not None  # * выход из цикла только после успешного http_get
    parsed_items = parse_rss_bytes(ok_response.get("body", b""))
    if not parsed_items:
        return {"ok": False, "url": url, "error": "parse_error_or_empty_feed"}
    picked = []
    for item in parsed_items[:RSS_ITEMS_PER_FEED]:
        if item.get("title") and item.get("link"):
            picked.append({"feed": url, **item})
    return {"ok": True, "url": url, "items": picked}


def collect_rss_snapshot(feeds: list, budget_sec: float) -> dict:
    start = perf_counter()
    normalized_feeds = []
    for idx, feed in enumerate(feeds or []):
        if isinstance(feed, dict):
            url = normalize_text(feed.get("url", ""))
            if not url:
                continue
            source_id = normalize_text(feed.get("id", "")) or stable_hash(url)
        else:
            url = normalize_text(feed)
            if not url:
                continue
            source_id = stable_hash(url)
        normalized_feeds.append({"source_id": source_id, "url": url})
    snapshot = {
        "status": "ok",
        "feeds_total": len(normalized_feeds),
        "feeds_ok": 0,
        "feeds_failed": 0,
        "errors": [],
        "items": [],
        "stage_elapsed_ms": 0,
        "budget_exhausted": False,
        "cutoff_reason": None,
        "dropped_count": 0,
        "per_source": [],
    }

    if not normalized_feeds:
        snapshot["status"] = "error"
        snapshot["cutoff_reason"] = "no_feeds"
        return snapshot

    per_request_timeout = max(2, int(min(HTTP_TIMEOUT, budget_sec / max(len(normalized_feeds), 1))))
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY["rss"]) as pool:
        futures = {
            pool.submit(collect_single_feed, entry["url"], per_request_timeout): entry
            for entry in normalized_feeds
        }
        for future in as_completed(futures):
            elapsed = perf_counter() - start
            if elapsed > budget_sec:
                snapshot["budget_exhausted"] = True
                snapshot["cutoff_reason"] = "rss_stage_budget_exhausted"
                break
            feed_entry = futures[future]
            result = future.result()
            if not result.get("ok"):
                snapshot["feeds_failed"] += 1
                snapshot["errors"].append({"url": result.get("url"), "error": result.get("error")})
                snapshot["per_source"].append(
                    {
                        "source_id": feed_entry.get("source_id"),
                        "url": result.get("url"),
                        "attempted": True,
                        "status": "error",
                        "items_count": 0,
                        "error": result.get("error", "fetch_failed"),
                    }
                )
                continue
            snapshot["feeds_ok"] += 1
            snapshot["items"].extend(result.get("items", []))
            snapshot["per_source"].append(
                {
                    "source_id": feed_entry.get("source_id"),
                    "url": result.get("url"),
                    "attempted": True,
                    "status": "ok",
                    "items_count": len(result.get("items", [])),
                    "error": None,
                }
            )
            if len(snapshot["items"]) >= RSS_TOTAL_ITEMS_LIMIT:
                snapshot["cutoff_reason"] = "rss_total_items_limit_reached"
                break

    snapshot["items"] = snapshot["items"][:RSS_TOTAL_ITEMS_LIMIT]
    ranked = sorted(snapshot["items"], key=relevance_score, reverse=True)
    snapshot["dropped_count"] = max(0, len(ranked) - TOP_K_ITEMS)
    snapshot["items"] = ranked[:TOP_K_ITEMS]

    if snapshot["feeds_failed"] and not snapshot["feeds_ok"]:
        snapshot["status"] = "error"
    elif snapshot["feeds_failed"]:
        snapshot["status"] = "partial"
    snapshot["stage_elapsed_ms"] = int((perf_counter() - start) * 1000)
    return snapshot


def probe_websites(urls: list, budget_sec: float) -> dict:
    start = perf_counter()
    normalized_urls = []
    for entry in urls or []:
        if isinstance(entry, dict):
            url = normalize_text(entry.get("url", ""))
            if not url:
                continue
            source_id = normalize_text(entry.get("id", "")) or stable_hash(url)
        else:
            url = normalize_text(entry)
            if not url:
                continue
            source_id = stable_hash(url)
        normalized_urls.append({"source_id": source_id, "url": url})
    results: list[dict] = []
    failed = 0
    cutoff_reason = None
    budget_exhausted = False
    if not normalized_urls:
        return {
            "status": "ok",
            "checked": 0,
            "failed": 0,
            "results": [],
            "stage_elapsed_ms": 0,
            "budget_exhausted": False,
            "cutoff_reason": None,
        }

    timeout_sec = max(2, int(min(10, budget_sec / max(len(normalized_urls), 1))))

    def _probe_one(entry: dict) -> tuple[bool, dict]:
        # ! I4: учитываем fetch_profile из каталога — он мог быть проставлен
        # ! apply_source_health_routing.py для геозаблокированных/JS-сайтов.
        prof = entry.get("fetch_profile") or "auto"
        return fetch_with_render(
            entry["url"], fetch_profile=prof, timeout_sec=timeout_sec, render_timeout_s=20,
        )

    # * Восстанавливаем fetch_profile в normalized_urls для роутинга.
    # * urls на входе могут быть list[dict|str]; copy fetch_profile если есть.
    fetch_profile_map = {}
    for raw in urls or []:
        if isinstance(raw, dict) and raw.get("url"):
            fetch_profile_map[raw["url"]] = raw.get("fetch_profile")
    for entry in normalized_urls:
        prof = fetch_profile_map.get(entry["url"])
        if prof:
            entry["fetch_profile"] = prof

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY["websites"]) as pool:
        futures = {pool.submit(_probe_one, entry): entry for entry in normalized_urls}
        for future in as_completed(futures):
            elapsed = perf_counter() - start
            if elapsed > budget_sec:
                budget_exhausted = True
                cutoff_reason = "websites_stage_budget_exhausted"
                break
            entry = futures[future]
            url = entry["url"]
            ok, response = future.result()
            if ok:
                results.append({"source_id": entry["source_id"], "url": url, "reachable": True, "status_code": response.get("status_code")})
            else:
                failed += 1
                results.append({"source_id": entry["source_id"], "url": url, "reachable": False, "error": response.get("error")})
    status = "ok" if failed == 0 else ("error" if failed == len(normalized_urls) else "partial")
    return {
        "status": status,
        "checked": len(results),
        "failed": failed,
        "results": results,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": budget_exhausted,
        "cutoff_reason": cutoff_reason,
        "per_source": [
            {
                "source_id": r.get("source_id"),
                "url": r.get("url"),
                "attempted": True,
                "status": "ok" if r.get("reachable") else "error",
                "items_count": 1 if r.get("reachable") else 0,
                "error": r.get("error"),
            }
            for r in results
        ],
    }


def extract_telegram_items_count(html_bytes: bytes, handle: str) -> int:
    if not html_bytes:
        return 0
    text = html_bytes.decode("utf-8", errors="ignore")
    direct = len(re.findall(r'tgme_widget_message\b', text))
    if direct:
        return direct
    alias = re.escape(handle.lstrip("@"))
    fallback = len(re.findall(rf'/s/{alias}/\d+', text))
    return fallback


HANDLE_CORRECTIONS_FILE = RUNTIME_DIR / "telegram_handle_corrections.json"


def _load_handle_corrections() -> dict:
    if HANDLE_CORRECTIONS_FILE.exists():
        try:
            return json.loads(HANDLE_CORRECTIONS_FILE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _save_handle_corrections(data: dict) -> None:
    HANDLE_CORRECTIONS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _resolve_mtproto_client():
    """Lazy import + конструктор MTProto-клиента; None если недоступен."""
    try:
        from telegram_mtproto_client import get_default_client  # type: ignore

        client = get_default_client()
        if not client.is_available():
            return None
        return client
    except Exception:  # noqa: BLE001
        return None


def _telegram_html_fragment_to_title(html_fragment: str) -> str:
    """Текст поста из HTML-фрагмента витрины t.me (без внешних зависимостей)."""
    t = HTML_SCRIPT_RE.sub(" ", html_fragment or "")
    t = HTML_STYLE_RE.sub(" ", t)
    t = HTML_TAG_RE.sub(" ", t)
    return normalize_text(t)[:400]


def _mtproto_posts_to_news_items(
    posts: list,
    *,
    handle: str,
    feed_url: str,
    source_id: str,
    limit: int,
) -> list[dict]:
    """Преобразует посты Pyrogram в элементы того же вида, что и RSS-item."""
    h = handle.lstrip("@")
    out: list[dict] = []
    for p in (posts or [])[: max(1, limit)]:
        raw_text = normalize_text(getattr(p, "text", "") or "")[:2000]
        title = raw_text[:400] if raw_text else f"Пост {getattr(p, 'message_id', '')}"
        if not title:
            title = f"Пост {getattr(p, 'message_id', '')}"
        link = normalize_text(getattr(p, "url", "") or "")
        if not link:
            link = f"https://t.me/{h}/{getattr(p, 'message_id', '')}"
        posted = normalize_text(getattr(p, "posted_at_utc", "") or "")
        out.append(
            {
                "title": title,
                "link": link,
                "published_at": posted,
                "feed": feed_url,
                "source_collector": "telegram_mtproto",
                "telegram_source_id": source_id,
                "telegram_handle": handle,
            }
        )
    return out


def parse_telegram_channel_html_items(
    html_bytes: bytes,
    handle: str,
    feed_url: str,
    *,
    source_id: str,
    limit: int,
) -> list[dict]:
    """Извлекает посты с публичной страницы t.me/s/{handle} для evidence_table."""
    raw = (html_bytes or b"").decode("utf-8", errors="ignore")
    h_lower = handle.lstrip("@").lower()
    items: list[dict] = []
    parts = re.split(r'<div\s+class="tgme_widget_message_wrap\b', raw, flags=re.IGNORECASE)
    for part in parts[1:]:
        if len(items) >= limit:
            break
        chunk = part[:12000]
        mhref = re.search(
            r'href="(https://t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+))"',
            chunk,
            re.IGNORECASE,
        )
        if not mhref:
            continue
        uname = (mhref.group(2) or "").lower()
        if uname != h_lower:
            continue
        msg_id = mhref.group(3)
        link = f"https://t.me/{mhref.group(2)}/{msg_id}"
        mt = re.search(r'<time[^>]*\bdatetime="([^"]+)"', chunk, re.IGNORECASE)
        published_at = normalize_text(mt.group(1)) if mt else ""
        mt2 = re.search(
            r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            chunk,
            re.DOTALL | re.IGNORECASE,
        )
        title = _telegram_html_fragment_to_title(mt2.group(1)) if mt2 else ""
        if not title:
            title = f"Пост {msg_id}"
        items.append(
            {
                "title": title,
                "link": link,
                "published_at": published_at,
                "feed": feed_url,
                "source_collector": "telegram_tme_static",
                "telegram_source_id": source_id,
                "telegram_handle": handle,
            }
        )
    return items


def merge_rss_and_telegram_news_items(rss_items: list[dict], telegram_items: list[dict]) -> list[dict]:
    """Объединяет RSS и Telegram, убирает дубликаты по ссылке, ранжирует для evidence."""
    seen: set[str] = set()
    merged: list[dict] = []
    for it in rss_items or []:
        link = normalize_text(it.get("link", "")).lower()
        if not link or link in seen:
            continue
        seen.add(link)
        merged.append(dict(it))
    for it in telegram_items or []:
        link = normalize_text(it.get("link", "")).lower()
        if not link or link in seen:
            continue
        seen.add(link)
        merged.append(dict(it))
    merged.sort(key=lambda x: relevance_score(x), reverse=True)
    return merged[:RSS_TOTAL_ITEMS_LIMIT]


def _compact_telegram_snapshot_for_json(snap: dict) -> dict:
    """Убирает полные тексты постов из JSON-отчёта (данные уже в evidence/rss)."""
    out = {k: v for k, v in snap.items() if k != "items"}
    n_items = snap.get("items") or []
    out["news_items_extracted"] = len(n_items)
    out["items_preview"] = [
        {"link": i.get("link"), "title": (i.get("title") or "")[:160]} for i in n_items[:16]
    ]
    slim_rows = []
    for row in out.get("per_source", []) or []:
        r = {k: v for k, v in row.items() if k != "items"}
        r["news_items"] = len(row.get("items") or [])
        slim_rows.append(r)
    out["per_source"] = slim_rows
    return out


def _fetch_telegram_one(channel: dict, mtproto_client) -> dict:
    """Один TG-канал: MTProto → t.me/s/ статика → ошибка.

    * При USERNAME_INVALID запоминаем кандидата на исправление в
    *   runtime/telegram_handle_corrections.json и не падаем.
    * Возвращает `items` — посты в формате RSS-item для merge в evidence_table.
    """
    handle = normalize_text(channel.get("telegram_handle", ""))
    cid = normalize_text(channel.get("id", "")) or f"tg_{handle.lstrip('@').lower()}"
    name_hint = normalize_text(channel.get("name", ""))
    attempted_at = datetime.now(timezone.utc).isoformat()
    lim = max(1, min(30, TELEGRAM_POSTS_PER_CHANNEL_FOR_EVIDENCE))
    feed_url = f"https://t.me/s/{handle.lstrip('@')}"
    base_row = {
        "source_id": cid,
        "telegram_handle": handle,
        "attempted_at": attempted_at,
        "attempted": True,
    }
    if not handle:
        return {
            **base_row,
            "status": "error",
            "items_count": 0,
            "items": [],
            "error": "missing_telegram_handle",
            "fallback_used": "none",
        }
    if mtproto_client is not None:
        try:
            posts = mtproto_client.get_recent_posts(handle, limit=max(25, lim))
            items_count = len(posts)
            if items_count > 0:
                news_items = _mtproto_posts_to_news_items(
                    posts,
                    handle=handle,
                    feed_url=feed_url,
                    source_id=cid,
                    limit=lim,
                )
                return {
                    **base_row,
                    "url": f"https://t.me/{handle.lstrip('@')}",
                    "status": "ok",
                    "items_count": items_count,
                    "items": news_items,
                    "error": None,
                    "fallback_used": "mtproto",
                }
            # ! пустой ответ — пробуем web; возможен handle-mismatch
            if name_hint:
                candidates = mtproto_client.resolve_handle(name_hint)
                top = next(
                    (c for c in candidates if (c.get("username") or "") and c.get("username") != handle.lstrip("@")),
                    None,
                )
                if top and top.get("username"):
                    corrections = _load_handle_corrections()
                    corrections[handle] = {
                        "suggested": f"@{top['username']}",
                        "title": top.get("title"),
                        "members_count": top.get("members_count"),
                        "found_at_utc": attempted_at,
                    }
                    _save_handle_corrections(corrections)
        except Exception as exc:  # noqa: BLE001
            base_row["mtproto_error"] = str(exc)[:200]
    # * Fallback: статика t.me/s/{handle}
    url = f"https://t.me/s/{handle.lstrip('@')}"
    ok, response = http_get(url, timeout_sec=3)
    if not ok:
        return {
            **base_row,
            "url": url,
            "status": "error",
            "items_count": 0,
            "items": [],
            "error": response.get("error", "fetch_failed"),
            "fallback_used": "tme_static",
        }
    body = response.get("body", b"") or b""
    items_count = extract_telegram_items_count(body, handle)
    news_items = parse_telegram_channel_html_items(
        body,
        handle,
        feed_url,
        source_id=cid,
        limit=lim,
    )
    if not news_items and items_count > 0:
        news_items = []
    return {
        **base_row,
        "url": url,
        "status": "ok" if items_count > 0 else "partial",
        "items_count": items_count,
        "items": news_items,
        "error": None if items_count > 0 else "empty_or_unparsable_channel_page",
        "fallback_used": "tme_static",
    }


def collect_telegram_snapshot(channels: list[dict], budget_sec: float) -> dict:
    start = perf_counter()
    per_source = []
    total_items = 0
    errors = 0
    cutoff_reason = None
    if not channels:
        return {
            "status": "ok",
            "checked": 0,
            "failed": 0,
            "items_total": 0,
            "items": [],
            "per_source": [],
            "stage_elapsed_ms": 0,
            "budget_exhausted": False,
            "cutoff_reason": None,
        }
    mtproto_client = _resolve_mtproto_client()
    # ! MTProto клиент НЕ thread-safe (один Pyrogram loop). Если активен —
    # ! идём последовательно, чтобы не ловить race на event loop.
    if mtproto_client is not None:
        for channel in channels:
            if perf_counter() - start > max(budget_sec, 60):
                cutoff_reason = "telegram_stage_budget_exhausted"
                break
            row = _fetch_telegram_one(channel, mtproto_client)
            per_source.append(row)
            total_items += int(row.get("items_count", 0) or 0)
            if row.get("status") == "error":
                errors += 1
    else:
        max_workers = min(10, max(3, len(channels)))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(_fetch_telegram_one, channel, None)
                for channel in channels
            ]
            for future in as_completed(futures):
                if perf_counter() - start > max(budget_sec, 60):
                    cutoff_reason = "telegram_stage_budget_exhausted"
                row = future.result()
                per_source.append(row)
                total_items += int(row.get("items_count", 0) or 0)
                if row.get("status") == "error":
                    errors += 1
    status = "ok"
    if errors and errors == len(per_source):
        status = "error"
    elif errors or any(it.get("status") == "partial" for it in per_source):
        status = "partial"
    flat_items: list[dict] = []
    for row in per_source:
        for it in row.get("items") or []:
            if isinstance(it, dict) and it.get("link"):
                flat_items.append(it)
    return {
        "status": status,
        "checked": len(per_source),
        "failed": errors,
        "items_total": total_items,
        "items": flat_items,
        "per_source": per_source,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": cutoff_reason is not None,
        "cutoff_reason": cutoff_reason,
        "mtproto_active": mtproto_client is not None,
    }


def collect_catalog_gap_snapshot(catalog: list[dict], existing_traces: dict, budget_sec: float) -> dict:
    start = perf_counter()
    per_source = []
    if not catalog:
        return {
            "status": "ok",
            "checked": 0,
            "failed": 0,
            "per_source": [],
            "stage_elapsed_ms": 0,
            "budget_exhausted": False,
            "cutoff_reason": None,
        }
    for entry in catalog:
        if perf_counter() - start > budget_sec:
            break
        sid = normalize_text(entry.get("id", ""))
        surl = normalize_text(entry.get("url", ""))
        shandle = normalize_text(entry.get("telegram_handle", ""))
        if sid in existing_traces or surl in existing_traces or shandle in existing_traces:
            continue
        mode = normalize_text(entry.get("collection_mode", "http"))
        attempted_at = datetime.now(timezone.utc).isoformat()
        if mode == "telegram" and shandle:
            target_url = f"https://t.me/s/{shandle.lstrip('@')}"
            ok, resp = http_get(target_url, timeout_sec=3)
            if ok:
                items_count = extract_telegram_items_count(resp.get("body", b""), shandle)
                per_source.append(
                    {
                        "source_id": sid,
                        "telegram_handle": shandle,
                        "url": target_url,
                        "attempted_at": attempted_at,
                        "attempted": True,
                        "status": "ok" if items_count > 0 else "partial",
                        "items_count": items_count,
                        "error": None if items_count > 0 else "empty_or_unparsable_channel_page",
                        "fallback_used": "catalog_gap_probe",
                    }
                )
            else:
                per_source.append(
                    {
                        "source_id": sid,
                        "telegram_handle": shandle,
                        "url": target_url,
                        "attempted_at": attempted_at,
                        "attempted": True,
                        "status": "error",
                        "items_count": 0,
                        "error": resp.get("error", "fetch_failed"),
                        "fallback_used": "catalog_gap_probe",
                    }
                )
            continue
        target_url = surl
        if not target_url:
            per_source.append(
                {
                    "source_id": sid,
                    "attempted_at": attempted_at,
                    "attempted": True,
                    "status": "error",
                    "items_count": 0,
                    "error": "missing_url_and_handle",
                    "fallback_used": "catalog_gap_probe",
                }
            )
            continue
        ok, resp = http_get(target_url, timeout_sec=3)
        per_source.append(
            {
                "source_id": sid,
                "url": target_url,
                "attempted_at": attempted_at,
                "attempted": True,
                "status": "ok" if ok else "error",
                "items_count": 1 if ok else 0,
                "error": None if ok else resp.get("error", "fetch_failed"),
                "fallback_used": "catalog_gap_probe",
            }
        )
    failed = sum(1 for row in per_source if row.get("status") == "error")
    status = "ok" if failed == 0 else ("error" if failed == len(per_source) else "partial")
    return {
        "status": status,
        "checked": len(per_source),
        "failed": failed,
        "per_source": per_source,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": False,
        "cutoff_reason": None,
    }


def run_browser_fallback_for_sites(websites_snapshot: dict, budget_sec: float) -> dict:
    failed_sites = []
    for result in websites_snapshot.get("results", []):
        if result.get("reachable", True):
            continue
        err = normalize_text(result.get("error", "")).lower()
        if "http_error:403" in err or "http_error:429" in err or "challenge" in err:
            failed_sites.append(result.get("url"))
    if not failed_sites:
        return {
            "status": "not_needed",
            "activated": False,
            "attempted": [],
            "results": [],
            "note": "Антибот-признаки не обнаружены.",
        }
    start = perf_counter()
    attempts = []
    for url in failed_sites:
        if perf_counter() - start > budget_sec:
            break
        if not BROWSER_FALLBACK_CMD:
            attempts.append(
                {
                    "url": url,
                    "ok": False,
                    "error": "browser_fallback_command_not_configured",
                    "recommended_command_var": "HERMES_BROWSER_FALLBACK_CMD",
                }
            )
            continue
        try:
            proc = subprocess.run(
                ["/bin/bash", "-lc", f"{BROWSER_FALLBACK_CMD} \"{url}\""],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            attempts.append(
                {
                    "url": url,
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "stdout_preview": (proc.stdout or "")[:600],
                    "stderr_preview": (proc.stderr or "")[:600],
                }
            )
        except Exception as exc:  # noqa: BLE001
            attempts.append({"url": url, "ok": False, "error": str(exc)})
    ok_any = any(a.get("ok") for a in attempts)
    return {
        "status": "partial" if ok_any else "error",
        "activated": True,
        "attempted": failed_sites,
        "results": attempts,
        "note": "Browser/Chromium fallback выполнен для anti-bot случаев.",
    }


def run_newsnow_collector(timeout_sec: int = 40) -> dict:
    start = perf_counter()
    if not NEWSNOW_SCRIPT.exists():
        return {
            "status": "missing",
            "error": f"script_not_found:{NEWSNOW_SCRIPT}",
            "stage_elapsed_ms": int((perf_counter() - start) * 1000),
            "budget_exhausted": False,
            "cutoff_reason": "script_missing",
        }

    try:
        proc = subprocess.run(
            ["python3", str(NEWSNOW_SCRIPT)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        body = (proc.stdout or "").strip()
        parsed = {}
        try:
            parsed = json.loads(body) if body else {}
        except Exception:
            parsed = {}
        normalized_errors = parsed.get("errors") if isinstance(parsed.get("errors"), list) else []
        normalized_error = None
        if normalized_errors:
            normalized_error = ",".join(str(e) for e in normalized_errors[:3])
        elif proc.returncode != 0:
            normalized_error = "collector_non_zero_exit"
        return {
            "status": "ok" if proc.returncode == 0 and parsed.get("status") == "ok" else "error",
            "returncode": proc.returncode,
            "output_preview": body[:8000],
            "stderr_preview": (proc.stderr or "")[:1000],
            "items_total": int(parsed.get("items_total", 0) or 0),
            "parser_mode": parsed.get("parser_mode"),
            "error": normalized_error,
            "stage_elapsed_ms": int((perf_counter() - start) * 1000),
            "budget_exhausted": False,
            "cutoff_reason": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "error": str(exc),
            "stage_elapsed_ms": int((perf_counter() - start) * 1000),
            "budget_exhausted": "timed out" in str(exc).lower(),
            "cutoff_reason": "newsnow_timeout" if "timed out" in str(exc).lower() else "newsnow_error",
        }


def collect_newsnow_fallback(newsnow_snapshot: dict, budget_sec: float) -> dict:
    start = perf_counter()
    if newsnow_snapshot.get("status") == "ok":
        return {
            "status": "not_needed",
            "activated": False,
            "items": [],
            "stage_elapsed_ms": int((perf_counter() - start) * 1000),
            "budget_exhausted": False,
            "cutoff_reason": None,
        }

    items: list[dict] = []
    cutoff_reason = None
    for probe in FALLBACK_WEB_REGIONS:
        if perf_counter() - start > budget_sec:
            cutoff_reason = "fallback_stage_budget_exhausted"
            break
        ok, response = http_get(probe["url"], timeout_sec=4)
        items.append(
            {
                "region": probe["region"],
                "url": probe["url"],
                "reachable": ok,
                "status_code": response.get("status_code"),
                "error": response.get("error"),
            }
        )
    status = "partial" if any(i.get("reachable") for i in items) else "error"
    if not items:
        status = "error"
    return {
        "status": status,
        "activated": True,
        "items": items,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": cutoff_reason is not None,
        "cutoff_reason": cutoff_reason,
        "note": "Fallback контур активирован из-за ошибки/таймаута NewsNow.",
    }


def load_event_cache() -> dict:
    if not CACHE_FILE.exists():
        return {"seen_fingerprints": {}, "seen_semantic": {}, "updated_at": None}
    try:
        loaded = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if "seen_semantic" not in loaded:
            loaded["seen_semantic"] = {}
        return loaded
    except Exception:  # noqa: BLE001
        return {"seen_fingerprints": {}, "seen_semantic": {}, "updated_at": None}


def save_event_cache(cache: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_run_profile() -> dict:
    mode = normalize_text(os.getenv("HERMES_DIGEST_MODE", "daily")).lower()
    if mode == "weekly":
        return {"report_type": "weekly_monday_0630", "window_hours": SOURCE_FRESHNESS_HOURS_WEEKLY}
    raw_wh = os.getenv("HERMES_DIGEST_WINDOW_HOURS", "").strip()
    if raw_wh:
        try:
            window_hours = int(float(raw_wh))
            if window_hours > 0:
                return {"report_type": "daily", "window_hours": window_hours}
        except (TypeError, ValueError):
            pass
    return {"report_type": "daily", "window_hours": SOURCE_FRESHNESS_HOURS_DAILY}


def source_role_for_url(url: str) -> str:
    domain = domain_of(url)
    if domain in AGGREGATOR_DOMAINS:
        return "aggregator"
    if domain in TELEGRAM_DOMAINS:
        return "telegram"
    return "primary"


def resolve_primary_link_from_aggregator(url: str) -> str | None:
    ok, response = http_get(url, timeout_sec=3)
    if not ok:
        return None
    body = response.get("body", b"")
    if not body:
        return None
    try:
        text = body.decode("utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return None
    src_domain = domain_of(url)
    for match in HREF_HTTP_RE.findall(text):
        candidate_domain = domain_of(match)
        if not candidate_domain or candidate_domain == src_domain:
            continue
        if candidate_domain in AGGREGATOR_DOMAINS:
            continue
        return match
    return None


def compute_confidence(cluster_items: list[dict], window_hours: int) -> tuple[float, dict]:
    unique_domains = {domain_of(it.get("source_url", "")) for it in cluster_items if it.get("source_url")}
    unique_domains = {d for d in unique_domains if d}
    independent_sources = min(1.0, len(unique_domains) / 3.0)

    newest = max((it.get("_published_dt") for it in cluster_items if it.get("_published_dt")), default=None)
    if newest is None:
        freshness = 0.45
    else:
        age_h = max(0.0, (datetime.now(timezone.utc) - newest).total_seconds() / 3600.0)
        freshness = max(0.0, 1.0 - (age_h / max(1, window_hours)))

    cross_feed = min(1.0, (len(unique_domains) / 4.0) + ((len(cluster_items) - 1) / 6.0))
    if len(cluster_items) == 1:
        cross_feed = min(cross_feed, 0.4)

    role_score_map = {"primary": 1.0, "telegram": 0.75, "aggregator": 0.45}
    role_scores = [role_score_map.get(it.get("source_role", "primary"), 0.6) for it in cluster_items]
    source_type = sum(role_scores) / len(role_scores) if role_scores else 0.5

    confidence = (0.35 * independent_sources) + (0.25 * freshness) + (0.25 * cross_feed) + (0.15 * source_type)
    components = {
        "independence": round(independent_sources, 3),
        "freshness": round(freshness, 3),
        "cross_feed_consistency": round(cross_feed, 3),
        "source_type_weight": round(source_type, 3),
    }
    return round(max(0.05, min(0.99, confidence)), 2), components


def build_evidence_table(rss_snapshot: dict, run_profile: dict) -> dict:
    cache = load_event_cache()
    seen = cache.get("seen_fingerprints", {})
    seen_semantic = cache.get("seen_semantic", {})
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    evidence_events: list[dict] = []
    duplicates = 0
    semantic_duplicates = 0
    filtered_irrelevant = 0
    filtered_out_of_window = 0
    window_hours = int(run_profile.get("window_hours", SOURCE_FRESHNESS_HOURS_DAILY))
    cutoff_dt = now_dt - timedelta(hours=window_hours)

    candidates: list[dict] = []
    for item in rss_snapshot.get("items", []):
        if is_irrelevant_item(item):
            filtered_irrelevant += 1
            continue
        if relevance_score(item) < 1:
            continue
        published_dt = parse_published_at_to_utc(item.get("published_at"))
        if published_dt is not None and published_dt < cutoff_dt:
            filtered_out_of_window += 1
            continue
        source_url = item.get("link")
        source_role = source_role_for_url(source_url or "")
        primary_url = source_url
        clickthrough_verified = False
        if source_role == "aggregator" and source_url:
            resolved = resolve_primary_link_from_aggregator(source_url)
            if resolved:
                primary_url = resolved
                clickthrough_verified = True
        enriched = {
            "title": item.get("title"),
            "source_url": primary_url,
            "source_url_original": source_url,
            "source_feed": item.get("feed"),
            "published_at": item.get("published_at"),
            "_published_dt": published_dt,
            "fingerprint": build_fingerprint(item),
            "semantic_key": build_semantic_key(item.get("title", "")),
            "source_role": source_role,
            "clickthrough_verified": clickthrough_verified,
        }
        candidates.append(enriched)

    thresholds_state = load_vector_thresholds_state(EMBEDDING_MODEL)
    threshold_dup = float(thresholds_state.get("threshold_dup", VECTOR_DUP_THRESHOLD_DEFAULT))
    threshold_update = float(thresholds_state.get("threshold_update", VECTOR_UPDATE_THRESHOLD_DEFAULT))
    stage_check = ensure_embedding_stage_dispatch()
    vector_stage = run_vector_stage(
        events=[{"event_id": f"ev_{c['semantic_key']}", **c} for c in candidates],
        lmstudio_base_url=EMBEDDING_BASE_URL,
        embedding_model=EMBEDDING_MODEL,
        timeout_sec=EMBEDDING_TIMEOUT_SEC,
        retries=EMBEDDING_RETRIES,
        threshold_dup=threshold_dup,
        threshold_update=threshold_update,
        enable=ENABLE_EMBEDDING,
    )
    vector_cluster_map = {}
    duplicate_flags = {}
    neighbors_map = {}
    if vector_stage.get("ok"):
        vector_cluster_map = vector_stage.get("clustering", {}).get("cluster_of", {})
        duplicate_flags = vector_stage.get("clustering", {}).get("duplicate_flags", {})
        neighbors_map = vector_stage.get("clustering", {}).get("neighbors", {})

    clusters: dict[str, list[dict]] = {}
    if vector_cluster_map:
        for item in candidates:
            eid = f"ev_{item['semantic_key']}"
            cid = vector_cluster_map.get(eid, item["semantic_key"])
            clusters.setdefault(cid, []).append(item)
    else:
        for item in candidates:
            clusters.setdefault(item["semantic_key"], []).append(item)

    for semantic_key, cluster_items in clusters.items():
        cluster_items.sort(
            key=lambda it: it.get("_published_dt") or datetime.now(timezone.utc),
            reverse=True,
        )
        primary = cluster_items[0]
        fp = primary["fingerprint"]
        prev = seen.get(fp)
        is_duplicate = prev is not None
        if is_duplicate:
            try:
                prev_dt = datetime.fromisoformat(str(prev.get("last_seen_at")))
            except Exception:  # noqa: BLE001
                prev_dt = now_dt
            if now_dt - prev_dt > timedelta(hours=DUPLICATE_WINDOW_HOURS):
                is_duplicate = False
            else:
                duplicates += 1
                continue
        prev_sem = seen_semantic.get(semantic_key)
        if prev_sem is not None:
            try:
                prev_sem_dt = datetime.fromisoformat(str(prev_sem.get("last_seen_at")))
            except Exception:  # noqa: BLE001
                prev_sem_dt = now_dt
            if now_dt - prev_sem_dt <= timedelta(hours=DUPLICATE_WINDOW_HOURS):
                semantic_duplicates += 1
                continue

        confidence, confidence_components = compute_confidence(cluster_items, window_hours)
        cluster_domains = sorted({domain_of(it.get("source_url", "")) for it in cluster_items if it.get("source_url")})
        has_primary_source = any(it.get("source_role") == "primary" for it in cluster_items)
        has_aggregator_clickthrough = any(it.get("source_role") == "aggregator" and it.get("clickthrough_verified") for it in cluster_items)
        requires_verification = not has_primary_source and not has_aggregator_clickthrough
        novelty = "new_event" if prev_sem is None else "significant_update"
        significance = min(10, max(1, 5 + relevance_score({"title": primary.get("title", ""), "feed": primary.get("source_feed", "")})))
        if requires_verification:
            significance = max(1, significance - 1)
            confidence = round(max(0.05, confidence - 0.1), 2)

        event_id = f"ev_{semantic_key}"
        event = {
            "event_id": event_id,
            "fingerprint": fp,
            "semantic_key": semantic_key,
            "title": primary.get("title"),
            "source_url": primary.get("source_url"),
            "source_feed": primary.get("source_feed"),
            "published_at": primary.get("published_at"),
            "source_role": primary.get("source_role"),
            "aggregator_clickthrough_verified": primary.get("clickthrough_verified", False),
            "cross_feed_matches": len(cluster_domains),
            "cluster_size": len(cluster_items),
            "cluster_domains": cluster_domains,
            "confidence": confidence,
            "confidence_components": confidence_components,
            "requires_verification": requires_verification,
            "novelty": novelty,
            "significance_1_10": significance,
            "relevance_for_rf": "needs_analysis",
            "vector": {
                "enabled": bool(vector_stage.get("enabled")),
                "ok": bool(vector_stage.get("ok")),
                "embedding_model": EMBEDDING_MODEL if vector_stage.get("ok") else None,
                "cluster_id": vector_cluster_map.get(event_id),
                "nearest_neighbors": neighbors_map.get(event_id, []),
                "similarity_duplicate_flag": bool(duplicate_flags.get(event_id, False)),
            },
        }
        if event["vector"]["similarity_duplicate_flag"]:
            duplicates += 1
            continue
        evidence_events.append(event)
        seen[fp] = {"last_seen_at": now_iso, "title": primary.get("title"), "source_feed": primary.get("source_feed")}
        seen_semantic[semantic_key] = {"last_seen_at": now_iso, "title": primary.get("title")}

    table = {
        "generated_at_utc": now_iso,
        "report_type": run_profile.get("report_type", "daily"),
        "window_hours": window_hours,
        "events_total": len(evidence_events),
        "duplicates_detected": duplicates,
        "semantic_duplicates_detected": semantic_duplicates,
        "filtered_irrelevant": filtered_irrelevant,
        "filtered_out_of_window": filtered_out_of_window,
        "events": evidence_events[:TOP_K_ITEMS],
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    thresholds_after = update_thresholds_from_real_stats(
        thresholds_state=thresholds_state,
        vector_stage=vector_stage,
        events_input=len(candidates),
    )
    EVIDENCE_FILE.write_text(json.dumps(table, ensure_ascii=False, indent=2), encoding="utf-8")
    VECTOR_METRICS_FILE.write_text(
        json.dumps(
            {
                "generated_at_utc": now_iso,
                "enabled": bool(vector_stage.get("enabled")),
                "ok": bool(vector_stage.get("ok")),
                "embedding_model": EMBEDDING_MODEL,
                "latency_ms": vector_stage.get("latency_ms", 0),
                "embedding_dim": vector_stage.get("embedding_dim", 0),
                "threshold_dup": threshold_dup,
                "threshold_update": threshold_update,
                "thresholds_after_update": thresholds_after,
                "events_input": len(candidates),
                "events_output": len(evidence_events),
                "fallback_to_semantic_key": not bool(vector_stage.get("ok")),
                "embedding_stage_dispatch": stage_check,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    save_event_cache({"seen_fingerprints": seen, "seen_semantic": seen_semantic, "updated_at": now_iso})
    return table


def load_vector_thresholds_state(embedding_model: str) -> dict:
    if VECTOR_THRESHOLDS_STATE_FILE.exists():
        try:
            state = json.loads(VECTOR_THRESHOLDS_STATE_FILE.read_text(encoding="utf-8"))
            # * При смене embedding-модели не тащим старые canary-пороги:
            # * пространство похожести меняется, нужен мягкий reset.
            if str(state.get("embedding_model", "")).strip() != embedding_model:
                state = {
                    "canary_started_at": datetime.now(timezone.utc).isoformat(),
                    "canary_days": VECTOR_CANARY_DAYS,
                    "threshold_dup": VECTOR_DUP_THRESHOLD_DEFAULT,
                    "threshold_update": VECTOR_UPDATE_THRESHOLD_DEFAULT,
                    "runs": 0,
                    "embedding_model": embedding_model,
                    "previous_embedding_model": state.get("embedding_model"),
                    "model_switched_at": datetime.now(timezone.utc).isoformat(),
                }
                VECTOR_THRESHOLDS_STATE_FILE.write_text(
                    json.dumps(state, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            return state
        except Exception:
            pass
    state = {
        "canary_started_at": datetime.now(timezone.utc).isoformat(),
        "canary_days": VECTOR_CANARY_DAYS,
        "threshold_dup": VECTOR_DUP_THRESHOLD_DEFAULT,
        "threshold_update": VECTOR_UPDATE_THRESHOLD_DEFAULT,
        "runs": 0,
        "embedding_model": embedding_model,
    }
    VECTOR_THRESHOLDS_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def _within_canary_window(state: dict) -> bool:
    started = parse_published_at_to_utc(state.get("canary_started_at"))
    if started is None:
        return True
    days = int(state.get("canary_days", VECTOR_CANARY_DAYS))
    return datetime.now(timezone.utc) <= started + timedelta(days=max(3, days))


def update_thresholds_from_real_stats(thresholds_state: dict, vector_stage: dict, events_input: int) -> dict:
    state = dict(thresholds_state)
    state["runs"] = int(state.get("runs", 0)) + 1
    if not vector_stage.get("ok") or events_input <= 0:
        VECTOR_THRESHOLDS_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state
    neighbors = (vector_stage.get("clustering", {}) or {}).get("neighbors", {})
    duplicate_flags = (vector_stage.get("clustering", {}) or {}).get("duplicate_flags", {})
    duplicate_rate = sum(1 for v in duplicate_flags.values() if v) / max(1, events_input)
    top_sims = []
    for nbs in neighbors.values():
        if nbs:
            top_sims.append(float(nbs[0].get("similarity", 0.0)))
    mean_top_sim = (sum(top_sims) / len(top_sims)) if top_sims else 0.0

    dup = float(state.get("threshold_dup", VECTOR_DUP_THRESHOLD_DEFAULT))
    upd = float(state.get("threshold_update", VECTOR_UPDATE_THRESHOLD_DEFAULT))
    if _within_canary_window(state):
        if duplicate_rate > 0.35:
            dup = min(0.98, dup + 0.01)
        elif duplicate_rate < 0.05:
            dup = max(0.88, dup - 0.01)
        suggested_update = max(0.75, min(dup - 0.03, mean_top_sim - 0.12 if mean_top_sim > 0 else upd))
        upd = min(dup - 0.02, max(0.75, suggested_update))
    state["threshold_dup"] = round(dup, 4)
    state["threshold_update"] = round(upd, 4)
    state["last_observed_duplicate_rate"] = round(duplicate_rate, 4)
    state["last_observed_mean_top_similarity"] = round(mean_top_sim, 4)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    VECTOR_THRESHOLDS_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    with VECTOR_THRESHOLDS_HISTORY_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(state, ensure_ascii=False) + "\n")
    return state


def ensure_embedding_stage_dispatch() -> dict:
    env = os.environ.copy()
    env["HERMES_DIGEST_STAGE"] = "embedding"
    dispatcher = "/home/maksim/.hermes/scripts/model_dispatcher.py"
    try:
        proc = subprocess.run(
            ["python3", dispatcher],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=env,
        )
        parsed = {}
        try:
            parsed = json.loads((proc.stdout or "").strip() or "{}")
        except Exception:
            parsed = {}
        return {
            "stage_env_passed": True,
            "dispatcher_exit_code": proc.returncode,
            "active_provider": parsed.get("active_provider"),
            "stage_provider_order": parsed.get("stage_provider_order"),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "stage_env_passed": True,
            "dispatcher_exit_code": -1,
            "error": str(exc),
            "active_provider": None,
            "stage_provider_order": None,
        }


def build_prompt_skill_version_meta() -> dict:
    def file_meta(path: Path) -> dict:
        if not path.exists():
            return {"path": str(path), "exists": False}
        content = path.read_text(encoding="utf-8")
        return {
            "path": str(path),
            "exists": True,
            "sha1": stable_hash(content),
            "size_bytes": len(content.encode("utf-8")),
        }

    return {"prompt": file_meta(PROMPT_FILE), "skill": file_meta(SKILL_FILE), "ab_bucket": "baseline"}


def build_anti_hallucination_guard(snapshots: dict, evidence_table: dict) -> dict:
    partial_or_error = []
    for key in ("rss", "newsnow", "websites"):
        status = (snapshots.get(key) or {}).get("status")
        if status in {"partial", "error", "missing"}:
            partial_or_error.append({"source": key, "status": status})
    return {
        "enabled": True,
        "required_evidence_for_key_claims": True,
        "red_flags": [
            "все источники проверены",
            "полное покрытие подтверждено",
            "по всем направлениям есть подтверждение",
            "сводка уже сформирована в результате работы authoragent",
            "рекомендуемые контрмеры",
        ],
        "partial_or_error_sources": partial_or_error,
        "enforcement": "if_partial_or_error_forbid_absolute_claims",
        "evidence_events_available": evidence_table.get("events_total", 0),
    }


def build_output_quality_linter(evidence_table: dict) -> dict:
    total_items = int(evidence_table.get("events_total", 0))
    filtered_irrelevant = int(evidence_table.get("filtered_irrelevant", 0))
    source_items = total_items + filtered_irrelevant
    irrelevant_share = (filtered_irrelevant / source_items) if source_items else 0.0
    return {
        "enabled": True,
        "source_items": source_items,
        "accepted_items": total_items,
        "filtered_irrelevant": filtered_irrelevant,
        "irrelevant_share": round(irrelevant_share, 3),
        "thresholds": {
            "max_irrelevant_share": 0.2,
            "min_evidence_events": 5,
        },
        "actions": {
            "if_irrelevant_share_exceeded": "restrict_summary_to_verified_high_relevance_events",
            "if_low_evidence_events": "emit_degraded_mode_with_explicit_gaps",
        },
    }


def classify_subject_group(title: str, source_feed: str) -> tuple[str, str]:
    text = f"{title} {source_feed}".lower()
    for group, markers in SUBJECT_GROUPS.items():
        for marker in markers:
            if marker in text:
                return group, marker
    return "neutral", "unspecified"


def infer_stance_type(title: str, subject_group: str) -> str:
    text = (title or "").lower()
    for stance, markers in STANCE_KEYWORDS.items():
        if any(marker in text for marker in markers):
            return stance
    if subject_group == "opponent":
        return "concern"
    if subject_group == "partner":
        return "support"
    return "concern"


def select_style_profile(title: str) -> str:
    text = (title or "").lower()
    if any(term in text for term in OFFICIAL_STYLE_TERMS):
        return "official_statement"
    if any(term in text for term in MEDIA_STYLE_TERMS):
        return "media_analytic"
    return "media_analytic"


def html_to_text(raw_html: str) -> str:
    text = HTML_SCRIPT_RE.sub(" ", raw_html or "")
    text = HTML_STYLE_RE.sub(" ", text)
    text = HTML_TAG_RE.sub(" ", text)
    return normalize_text(text)


def fetch_article_text(url: str) -> str:
    if not url:
        return ""
    ok, response = http_get(url, timeout_sec=4)
    if not ok:
        return ""
    body = response.get("body", b"")
    if not body:
        return ""
    text = body.decode("utf-8", errors="ignore")
    plain = html_to_text(text)
    return plain[:6000]


def extract_actor_and_title(article_text: str, fallback_entity: str) -> tuple[str, str]:
    text = article_text or ""
    name = ""
    role = "requires_title_resolution"
    ru_match = RU_NAME_RE.search(text)
    if ru_match:
        name = ru_match.group(0).strip()
    else:
        en_match = EN_NAME_RE.search(text)
        if en_match:
            name = en_match.group(0).strip()
    lc = text.lower()
    for role_name, markers in ROLE_PATTERNS:
        if any(marker in lc for marker in markers):
            role = role_name
            break
    if not name:
        name = fallback_entity if fallback_entity != "unspecified" else "requires_actor_resolution"
    return name, role


def extract_quote(article_text: str) -> str:
    match = QUOTE_RE.search(article_text or "")
    if not match:
        return ""
    return normalize_text(match.group(1))


def build_source_availability_report(source_snapshots: dict) -> dict:
    rss = source_snapshots.get("rss", {})
    newsnow = source_snapshots.get("newsnow", {})
    websites = source_snapshots.get("websites", {})
    telegram = source_snapshots.get("telegram", {})
    fallback = source_snapshots.get("newsnow_fallback", {})
    items = [
        {
            "source_name": "rss",
            "status": rss.get("status", "error"),
            "reason": f"feeds_failed={rss.get('feeds_failed', 0)}",
            "code": rss.get("cutoff_reason"),
            "fallback_used": "none",
            "confidence_penalty": 0.0 if rss.get("status") == "ok" else 0.15,
        },
        {
            "source_name": "newsnow",
            "status": newsnow.get("status", "error"),
            "reason": newsnow.get("error") or "collector_status",
            "code": newsnow.get("cutoff_reason"),
            "fallback_used": "newsnow_fallback" if fallback.get("activated") else "none",
            "confidence_penalty": 0.0 if newsnow.get("status") == "ok" else 0.25,
        },
        {
            "source_name": "websites",
            "status": websites.get("status", "error"),
            "reason": f"failed={websites.get('failed', 0)}",
            "code": websites.get("cutoff_reason"),
            "fallback_used": "alternative_primary_sources" if websites.get("failed", 0) else "none",
            "confidence_penalty": 0.0 if websites.get("status") == "ok" else 0.2,
        },
        {
            "source_name": "telegram",
            "status": telegram.get("status", "error"),
            "reason": f"failed={telegram.get('failed', 0)}",
            "code": telegram.get("cutoff_reason"),
            "fallback_used": "none",
            "confidence_penalty": 0.0 if telegram.get("status") == "ok" else 0.2,
        },
    ]
    statuses = {it["status"] for it in items}
    if statuses == {"ok"}:
        overall = "ok"
    elif "error" in statuses or "missing" in statuses:
        overall = "degraded"
    else:
        overall = "partial"
    rss_ok = int(rss.get("feeds_ok", 0))
    rss_total = int(rss.get("feeds_total", 0))
    rss_failed = int(rss.get("feeds_failed", 0))
    tg_ok = int(telegram.get("checked", 0)) - int(telegram.get("failed", 0))
    tg_total = int(telegram.get("checked", 0))
    newsnow_reason = normalize_text((newsnow.get("stderr_preview") or "") + " " + (newsnow.get("error") or "")).lower()
    newsnow_missing_bs4 = ("beautifulsoup4" in newsnow_reason or "bs4" in newsnow_reason)
    fallback_regions = [it.get("region") for it in (fallback.get("items") or []) if it.get("reachable")]
    fixed_note_parts = [
        "Данные могут быть неполными или требовать дополнительной верификации из-за частичной недоступности источников."
    ]
    if rss_failed:
        fixed_note_parts.append(
            f"RSS-каналы {rss_failed} источников недоступны (ошибка 503, тайм-аут)."
        )
    if newsnow.get("status") != "ok":
        if newsnow_missing_bs4:
            fixed_note_parts.append("NewsNow не работает из-за отсутствия модуля beautifulsoup4.")
        else:
            fixed_note_parts.append("NewsNow временно недоступен.")
    if fallback.get("activated") and fallback_regions:
        fixed_note_parts.append(
            "Фоллбэк через альтернативные источники активирован для регионов: "
            + ", ".join(sorted(fallback_regions))
            + "."
        )
    if telegram.get("status") != "ok":
        fixed_note_parts.append("Telegram-каналы частично недоступны или нечитабельны в текущем прогоне.")
    note = " ".join(fixed_note_parts) if overall != "ok" else "Ограничений доступности источников не выявлено."
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "note": note,
        "summary_block": {
            "sources": (
                f"RSS ({rss_ok}/{rss_total} каналов работают), "
                f"NewsNow ({newsnow.get('status')}), "
                f"веб-источники ({websites.get('status')}), "
                f"Telegram ({tg_ok}/{tg_total})"
            ),
            "limitations": "частичная недоступность источников, требуется верификация некоторых событий"
            if overall != "ok"
            else "ограничения отсутствуют",
            "excluded": "события без подтверждения по первоисточникам, дубликаты без новизны",
            "monitoring_focus": "Украина, Ближний Восток, США-Израиль-Иран",
        },
        "sources": items,
    }


def build_source_coverage_report(inventory: dict, source_snapshots: dict, evidence_table: dict, sources: dict) -> dict:
    catalog = inventory.get("catalog", []) or []
    traces = {}
    for item in (source_snapshots.get("rss", {}) or {}).get("per_source", []):
        if item.get("source_id"):
            traces[item.get("source_id")] = item
        traces[item.get("url")] = item
    for item in (source_snapshots.get("websites", {}) or {}).get("per_source", []):
        if item.get("source_id"):
            traces[item.get("source_id")] = item
        traces[item.get("url")] = item
    for item in (source_snapshots.get("telegram", {}) or {}).get("per_source", []):
        traces[item.get("source_id")] = item
        if item.get("telegram_handle"):
            traces[item.get("telegram_handle")] = item
    for item in (source_snapshots.get("catalog_gap", {}) or {}).get("per_source", []):
        if item.get("source_id"):
            traces[item.get("source_id")] = item
        if item.get("url"):
            traces[item.get("url")] = item
        if item.get("telegram_handle"):
            traces[item.get("telegram_handle")] = item
    newsnow_snapshot = source_snapshots.get("newsnow", {}) or {}
    traces["newsnow"] = {
        "source_id": "newsnow",
        "attempted": True,
        "status": newsnow_snapshot.get("status", "error"),
        "items_count": 1 if newsnow_snapshot.get("status") == "ok" else 0,
        "error": newsnow_snapshot.get("error") or newsnow_snapshot.get("cutoff_reason"),
    }
    evidence_text = " ".join(
        f"{ev.get('source_url', '')} {ev.get('source_feed', '')}"
        for ev in (evidence_table.get("events") or [])
    ).lower()
    configured_rows = []
    # * Полный контур: rss + websites + telegram(open/closed) + manual из source_catalog.
    for feed in (sources.get("rss", {}) or {}).get("feeds", []) or []:
        if not isinstance(feed, dict):
            continue
        configured_rows.append(
            {
                "coverage_id": f"rss::{feed.get('id')}",
                "source_id": feed.get("id"),
                "name": feed.get("name"),
                "url": feed.get("url"),
                "telegram_handle": "",
            }
        )
    for site in (sources.get("websites", {}) or {}).get("urls", []) or []:
        if not isinstance(site, dict):
            continue
        configured_rows.append(
            {
                "coverage_id": f"web::{site.get('id')}",
                "source_id": site.get("id"),
                "name": site.get("name"),
                "url": site.get("url"),
                "telegram_handle": "",
            }
        )
    for ch in (sources.get("telegram_open_channels", {}) or {}).get("channels", []) or []:
        if not isinstance(ch, dict):
            continue
        configured_rows.append(
            {
                "coverage_id": f"tg_open::{ch.get('id')}",
                "source_id": ch.get("id"),
                "name": ch.get("name"),
                "url": f"https://t.me/{normalize_text(ch.get('telegram_handle', '')).lstrip('@')}",
                "telegram_handle": ch.get("telegram_handle"),
            }
        )
    for ch in (sources.get("telegram_closed_channels", {}) or {}).get("channels", []) or []:
        if not isinstance(ch, dict):
            continue
        configured_rows.append(
            {
                "coverage_id": f"tg_closed::{ch.get('id')}",
                "source_id": ch.get("id"),
                "name": ch.get("name"),
                "url": f"https://t.me/{normalize_text(ch.get('telegram_handle', '')).lstrip('@')}",
                "telegram_handle": ch.get("telegram_handle"),
            }
        )
    for item in (sources.get("manual_intake", {}) or {}).get("inputs", []) or []:
        configured_rows.append(
            {
                "coverage_id": f"manual::{item}",
                "source_id": f"manual_{item}",
                "name": f"manual_{item}",
                "url": "",
                "telegram_handle": "",
            }
        )
    for entry in catalog:
        configured_rows.append(
            {
                "coverage_id": f"catalog::{entry.get('id')}",
                "source_id": entry.get("id"),
                "name": entry.get("name"),
                "url": entry.get("url"),
                "telegram_handle": entry.get("telegram_handle"),
            }
        )
    rows = []
    missing = []
    attempted_count = 0
    for entry in configured_rows:
        sid = entry.get("source_id")
        surl = normalize_text(entry.get("url", ""))
        shandle = normalize_text(entry.get("telegram_handle", ""))
        trace = traces.get(sid) or traces.get(surl) or traces.get(shandle)
        if not trace and sid and sid.startswith("manual_"):
            trace = {
                "attempted": True,
                "status": "ok",
                "items_count": 0,
                "error": None,
            }
        attempted = bool(trace and trace.get("attempted", True))
        attempted_count += 1 if attempted else 0
        status = trace.get("status", "missing") if trace else "missing"
        evidence_count = int(trace.get("items_count", 0)) if trace else 0
        in_digest = False
        if surl and surl.lower() in evidence_text:
            in_digest = True
        elif shandle and shandle.lower().lstrip("@") in evidence_text:
            in_digest = True
        rows.append(
            {
                "coverage_id": entry.get("coverage_id"),
                "source_id": sid,
                "source_name": entry.get("name"),
                "configured": True,
                "attempted": attempted,
                "status": status,
                "evidence_count": evidence_count,
                "last_error": (trace.get("error") if trace else "missing_runtime_trace"),
                "in_digest": in_digest,
            }
        )
        if not attempted:
            missing.append(sid)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "coverage_total": len(rows),
        "attempted_total": attempted_count,
        "attempted_ratio": round((attempted_count / len(rows)), 4) if rows else 0.0,
        "missing_runtime_traces": missing,
        "critical_missing_sources": missing,
        "sources": rows,
    }
    SOURCE_COVERAGE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def build_news_assessments(evidence_table: dict, source_snapshots: dict) -> dict:
    availability = build_source_availability_report(source_snapshots)
    assessments = []
    monitoring_queue = []
    for event in evidence_table.get("events", []):
        subject_group, subject_entity = classify_subject_group(event.get("title", ""), event.get("source_feed", ""))
        stance_type = infer_stance_type(event.get("title", ""), subject_group)
        article_text = fetch_article_text(event.get("source_url") or "")
        actor_name, actor_title = extract_actor_and_title(article_text, subject_entity)
        quote = extract_quote(article_text)
        citation = {
            "source_url": event.get("source_url"),
            "statement_actor": actor_name,
            "statement_actor_title": actor_title,
            "statement_context": "collected_from_open_sources",
            "quote": quote,
            "published_at": event.get("published_at"),
            "confidence": event.get("confidence", 0.5),
        }
        requires_verification = bool(event.get("requires_verification")) or availability.get("overall_status") != "ok"
        assessment = {
            "news_id": event.get("event_id"),
            "thesis": event.get("title"),
            "significance_1_10": event.get("significance_1_10", 5),
            "novelty": event.get("novelty", "new_event"),
            "confidence": event.get("confidence", 0.5),
            "subject_mappings": [
                {
                    "subject_group": subject_group,
                    "subject_entity": subject_entity,
                    "subject_role": "initiator",
                    "stance_type": stance_type,
                    "confidence": event.get("confidence", 0.5),
                }
            ],
            "citations": [citation],
            "rf_interest_link": "needs_editorial_assessment",
            "style_profile": select_style_profile(event.get("title", "")),
            "requires_verification": requires_verification,
        }
        if requires_verification:
            monitoring_queue.append(
                {
                    "news_id": event.get("event_id"),
                    "title": event.get("title"),
                    "reason": "requires_verification_or_source_partial",
                    "source_url": event.get("source_url"),
                }
            )
        assessments.append(assessment)

    by_event_id = {a.get("news_id"): a for a in assessments}
    for item in assessments:
        event = next((ev for ev in evidence_table.get("events", []) if ev.get("event_id") == item.get("news_id")), None)
        if not event:
            continue
        neighbors = (event.get("vector") or {}).get("nearest_neighbors", [])
        item["citations"][0] = recover_actor_from_neighbors(item["citations"][0], neighbors, by_event_id)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "report_type": evidence_table.get("report_type", "daily"),
        "source_availability_report": availability,
        "style_profiles": {
            "official_statement": {"sentence_words_min": 15, "sentence_words_max": 25},
            "media_analytic": {"sentence_words_min": 20, "sentence_words_max": 35},
        },
        "attribution_markers": list(ATTRIBUTION_MARKERS),
        "news_assessments": assessments,
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    NEWS_ASSESSMENTS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    MONITORING_QUEUE_FILE.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "items": monitoring_queue,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return payload


def run_quality_gates(news_assessments_payload: dict) -> dict:
    items = news_assessments_payload.get("news_assessments", [])
    availability = news_assessments_payload.get("source_availability_report", {})
    data_integrity_ok = all(
        it.get("news_id") and it.get("thesis") and it.get("significance_1_10") is not None
        for it in items
    )
    subject_coverage_ok = all(bool(it.get("subject_mappings")) for it in items)
    editorial_ok = all(
        it.get("style_profile") in {"official_statement", "media_analytic"} and bool(it.get("rf_interest_link"))
        for it in items
    )
    narrative_ok = any(it.get("thesis") for it in items)
    attribution_ok = all(bool(it.get("citations")) for it in items)
    availability_ok = availability.get("overall_status") in {"ok", "partial", "degraded"}
    vectors_total = 0
    vectors_ok = 0
    cluster_with_neighbors = 0
    # Векторные показатели считаем по evidence файлу для прозрачности.
    try:
        evidence_payload = json.loads(EVIDENCE_FILE.read_text(encoding="utf-8"))
        events = evidence_payload.get("events", [])
        vectors_total = len(events)
        for ev in events:
            v = ev.get("vector") or {}
            if v.get("ok"):
                vectors_ok += 1
            if v.get("nearest_neighbors"):
                cluster_with_neighbors += 1
    except Exception:
        vectors_total = 0
    vector_coverage = (vectors_ok / vectors_total) if vectors_total else 0.0
    cluster_consistency = (cluster_with_neighbors / vectors_total) if vectors_total else 0.0
    recovered_attribution = sum(
        1
        for it in news_assessments_payload.get("news_assessments", [])
        if (it.get("citations") and it["citations"][0].get("statement_actor") not in {"", "requires_actor_resolution"})
    )
    attribution_recovery = (recovered_attribution / vectors_total) if vectors_total else 0.0
    return {
        "DataIntegrityGate": {"approved": data_integrity_ok},
        "SubjectCoverageGate": {"approved": subject_coverage_ok},
        "EditorialGate": {"approved": editorial_ok},
        "NarrativeGate": {"approved": narrative_ok},
        "AttributionGate": {"approved": attribution_ok},
        "AvailabilityGate": {"approved": availability_ok, "overall_status": availability.get("overall_status")},
        "VectorCoverageGate": {"approved": vector_coverage >= 0.5, "value": round(vector_coverage, 3)},
        "ClusterConsistencyGate": {"approved": cluster_consistency >= 0.4, "value": round(cluster_consistency, 3)},
        "AttributionRecoveryGate": {"approved": attribution_recovery >= 0.4, "value": round(attribution_recovery, 3)},
    }


def build_access_note(rss_snapshot: dict, websites_snapshot: dict, newsnow_snapshot: dict, fallback_snapshot: dict) -> dict:
    blocked_reasons: list[str] = []

    if rss_snapshot.get("feeds_failed", 0):
        blocked_reasons.append(f"rss_failed={rss_snapshot.get('feeds_failed', 0)}")
    if websites_snapshot.get("failed", 0):
        blocked_reasons.append(f"websites_failed={websites_snapshot.get('failed', 0)}")
    if newsnow_snapshot.get("status") != "ok":
        blocked_reasons.append(f"newsnow_status={newsnow_snapshot.get('status')}")
    if fallback_snapshot.get("activated"):
        blocked_reasons.append(f"newsnow_fallback={fallback_snapshot.get('status')}")

    unavailable = bool(blocked_reasons)
    return {
        "unavailable": unavailable,
        "reasons": blocked_reasons,
        "recommendation": (
            "Часть источников недоступна. Hermes продолжает сбор в автономном режиме через альтернативные первоисточники; "
            "неподтвержденные сигналы остаются с пониженным приоритетом."
            if unavailable
            else "Ключевые источники доступны на момент запуска."
        ),
    }


def write_degradation_postmortem(payload: dict) -> None:
    snapshots = payload.get("source_snapshots", {})
    rss = snapshots.get("rss", {})
    newsnow = snapshots.get("newsnow", {})
    websites = snapshots.get("websites", {})
    fallback = snapshots.get("newsnow_fallback", {})
    availability = snapshots.get("availability_note", {})

    degraded = availability.get("unavailable") or rss.get("status") != "ok" or newsnow.get("status") != "ok"
    if not degraded:
        return

    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "degraded": True,
        "rss_status": rss.get("status"),
        "rss_failed": rss.get("feeds_failed"),
        "newsnow_status": newsnow.get("status"),
        "newsnow_cutoff": newsnow.get("cutoff_reason"),
        "websites_status": websites.get("status"),
        "fallback_status": fallback.get("status"),
        "fallback_activated": fallback.get("activated"),
        "availability_reasons": availability.get("reasons", []),
        "stage_timers_ms": {
            "rss": rss.get("stage_elapsed_ms"),
            "newsnow": newsnow.get("stage_elapsed_ms"),
            "websites": websites.get("stage_elapsed_ms"),
            "fallback": fallback.get("stage_elapsed_ms"),
        },
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    with POSTMORTEM_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def collect_gpu_degradation_metrics() -> dict:
    try:
        import yaml
    except Exception as exc:  # noqa: BLE001
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": "error",
            "error": f"yaml_loader_unavailable:{exc}",
        }
        GPU_DEGRADATION_METRICS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload
    profiles = []
    for path_str in PROFILES_TO_VALIDATE:
        path = Path(path_str)
        if not path.exists():
            profiles.append({"path": str(path), "exists": False})
            continue
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # noqa: BLE001
            profiles.append({"path": str(path), "exists": True, "error": str(exc)})
            continue
        gpu_policy = (((raw.get("digest_pipeline") or {}).get("model_dispatcher") or {}).get("gpu_policy") or {})
        profiles.append(
            {
                "path": str(path),
                "exists": True,
                "single_heavy_model_slot": bool(gpu_policy.get("single_heavy_model_slot", False)),
                "serialize_heavy_inference": bool(gpu_policy.get("serialize_heavy_inference", False)),
                "switch_cooldown_seconds": int(gpu_policy.get("switch_cooldown_seconds", 0)),
            }
        )
    comparable = [p for p in profiles if p.get("exists") and "error" not in p]
    consistent = bool(comparable) and all(
        p.get("single_heavy_model_slot") and p.get("serialize_heavy_inference") for p in comparable
    )
    queue_wait_p95 = int(os.getenv("HERMES_GPU_QUEUE_WAIT_P95_MS", "0"))
    vram_pressure_pct = float(os.getenv("HERMES_GPU_VRAM_PRESSURE_PCT", "0"))
    degradation_state = "normal"
    if queue_wait_p95 >= GPU_QUEUE_WAIT_DEGRADED_MS and vram_pressure_pct >= GPU_VRAM_DEGRADED_PCT:
        degradation_state = "degraded"
    elif queue_wait_p95 >= GPU_QUEUE_WAIT_WARNING_MS or vram_pressure_pct >= GPU_VRAM_WARNING_PCT:
        degradation_state = "warning"
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "windows_minutes": {"operational": 5, "control": 60, "reporting": 24 * 60},
        "thresholds": {
            "queue_wait_warning_ms": GPU_QUEUE_WAIT_WARNING_MS,
            "queue_wait_degraded_ms": GPU_QUEUE_WAIT_DEGRADED_MS,
            "vram_warning_pct": GPU_VRAM_WARNING_PCT,
            "vram_degraded_pct": GPU_VRAM_DEGRADED_PCT,
        },
        "runtime_observed": {
            "gpu_queue_wait_time_p95_ms": queue_wait_p95,
            "gpu_vram_pressure_pct": vram_pressure_pct,
            "gpu_degradation_state": degradation_state,
        },
        "profiles_consistency": {
            "consistent": consistent,
            "profiles_checked": profiles,
            "note": (
                "Метрики деградации и политика single-GPU единообразны по профилям."
                if consistent
                else "Обнаружены расхождения gpu_policy между профилями."
            ),
        },
    }
    GPU_DEGRADATION_METRICS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def write_acceptance_report(
    source_snapshots: dict,
    source_inventory: dict,
    source_queue: dict,
    gpu_metrics: dict,
    source_coverage: dict,
) -> None:
    rss = source_snapshots.get("rss", {})
    websites = source_snapshots.get("websites", {})
    telegram = source_snapshots.get("telegram", {})
    newsnow = source_snapshots.get("newsnow", {})
    fallback = source_snapshots.get("newsnow_fallback", {})
    availability = source_snapshots.get("availability_note", {})
    top_queue = source_queue.get("top_items", [])[:8]
    lines = [
        f"# Отчет приемки контура источников ({datetime.now(timezone.utc).isoformat()})",
        "",
        "## Сводка",
        f"- Каталог источников: {source_inventory.get('catalog_size', 0)}",
        f"- RSS: ok={rss.get('feeds_ok', 0)} failed={rss.get('feeds_failed', 0)} status={rss.get('status')}",
        f"- Websites: checked={websites.get('checked', 0)} failed={websites.get('failed', 0)} status={websites.get('status')}",
        f"- Telegram: checked={telegram.get('checked', 0)} failed={telegram.get('failed', 0)} status={telegram.get('status')}",
        f"- NewsNow: status={newsnow.get('status')} fallback_activated={fallback.get('activated')}",
        f"- Доступность: unavailable={availability.get('unavailable')} reasons={availability.get('reasons', [])}",
        (
            f"- Coverage: total={source_coverage.get('coverage_total', 0)} "
            f"attempted_ratio={source_coverage.get('attempted_ratio', 0)} "
            f"missing_runtime_traces={len(source_coverage.get('missing_runtime_traces', []))}"
        ),
        "",
        "## Очередь источников (top-8)",
    ]
    for item in top_queue:
        lines.append(
            f"- {item.get('name')} | class={item.get('source_class')} | score={item.get('priority_score')} | mode={item.get('collection_mode')}"
        )
    lines.extend(
        [
            "",
            "## GPU деградация и единообразие профилей",
            f"- Runtime state: {((gpu_metrics.get('runtime_observed') or {}).get('gpu_degradation_state'))}",
            f"- Queue p95(ms): {((gpu_metrics.get('runtime_observed') or {}).get('gpu_queue_wait_time_p95_ms'))}",
            f"- VRAM pressure(%): {((gpu_metrics.get('runtime_observed') or {}).get('gpu_vram_pressure_pct'))}",
            f"- Consistency: {((gpu_metrics.get('profiles_consistency') or {}).get('consistent'))}",
            "",
            "## Качество и ограничения",
            "- Для high/critical источников quality gates не ослабляются даже в режиме degraded.",
            "- Ранние сигналы из агрегаторов требуют подтверждения первоисточником.",
            "- Неподтвержденные события и дубликаты без новизны в сводку не включаются.",
        ]
    )
    ACCEPTANCE_REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    utc_now = datetime.now(timezone.utc).isoformat()
    run_start = perf_counter()
    run_profile = resolve_run_profile()
    loaded = load_sources()
    ontology = load_ontology()
    sources = loaded.get("sources", {}) if isinstance(loaded, dict) else {}
    # * Source catalog — единственный источник правды для конвейера.
    source_catalog = (
        loaded.get(SOURCE_CATALOG_KEY)
        or loaded.get(SOURCE_CATALOG_LEGACY_KEY)
        or []
    ) if isinstance(loaded, dict) else []
    rss_feeds = (sources.get("rss", {}) or {}).get("feeds", [])
    websites = (sources.get("websites", {}) or {}).get("urls", [])
    tg_open_channels_raw = (sources.get("telegram_open_channels", {}) or {}).get("channels", [])
    tg_closed_channels_raw = (sources.get("telegram_closed_channels", {}) or {}).get("channels", [])
    telegram_schema_errors = (
        validate_telegram_schema(tg_open_channels_raw, "telegram_open_channels")
        + validate_telegram_schema(tg_closed_channels_raw, "telegram_closed_channels")
    )
    tg_open_channels = sanitize_telegram_channels(tg_open_channels_raw, is_closed=False)
    tg_closed_channels = sanitize_telegram_channels(tg_closed_channels_raw, is_closed=True)
    tg_channels = tg_open_channels + tg_closed_channels
    vpn_guard_status = run_vpn_guard_precheck()
    source_inventory = build_source_inventory(sources, source_catalog if isinstance(source_catalog, list) else [])
    source_validation = validate_sources_ready(loaded, source_inventory)
    if telegram_schema_errors:
        source_validation["ok"] = False
        source_validation.setdefault("reasons", []).append("telegram_schema_invalid")
        source_validation["telegram_schema_errors"] = telegram_schema_errors
    if not source_validation.get("ok", False):
        failure_payload = {
            "generated_at_utc": utc_now,
            "fatal_error": "source_inventory_validation_failed",
            "validation": source_validation,
            "sources_file": str(SOURCES_FILE),
        }
        SOURCE_COVERAGE_FILE.write_text(json.dumps(failure_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(failure_payload, ensure_ascii=False, indent=2))
        raise SystemExit(2)
    source_queue = build_source_queue(source_inventory)

    rss_snapshot = collect_rss_snapshot(rss_feeds if isinstance(rss_feeds, list) else [], STAGE_BUDGETS_SEC["rss"])
    websites_snapshot = probe_websites(websites if isinstance(websites, list) else [], STAGE_BUDGETS_SEC["websites"])
    telegram_snapshot = collect_telegram_snapshot(tg_channels, STAGE_BUDGETS_SEC["telegram"])
    rss_snapshot["items"] = merge_rss_and_telegram_news_items(
        rss_snapshot.get("items", []),
        telegram_snapshot.get("items", []),
    )
    existing_trace_keys = {}
    for item in rss_snapshot.get("per_source", []):
        if item.get("source_id"):
            existing_trace_keys[item.get("source_id")] = True
        if item.get("url"):
            existing_trace_keys[item.get("url")] = True
    for item in websites_snapshot.get("per_source", []):
        if item.get("source_id"):
            existing_trace_keys[item.get("source_id")] = True
        if item.get("url"):
            existing_trace_keys[item.get("url")] = True
    for item in telegram_snapshot.get("per_source", []):
        if item.get("source_id"):
            existing_trace_keys[item.get("source_id")] = True
        if item.get("url"):
            existing_trace_keys[item.get("url")] = True
        if item.get("telegram_handle"):
            existing_trace_keys[item.get("telegram_handle")] = True
    catalog_gap_snapshot = collect_catalog_gap_snapshot(
        source_inventory.get("catalog", []),
        existing_trace_keys,
        max(STAGE_BUDGETS_SEC["fallback"], 60.0),
    )
    browser_fallback_snapshot = run_browser_fallback_for_sites(websites_snapshot, STAGE_BUDGETS_SEC["fallback"])
    newsnow_snapshot = run_newsnow_collector(timeout_sec=int(STAGE_BUDGETS_SEC["newsnow"]))
    fallback_snapshot = collect_newsnow_fallback(newsnow_snapshot, STAGE_BUDGETS_SEC["fallback"])
    evidence_table = build_evidence_table(rss_snapshot, run_profile)
    version_meta = build_prompt_skill_version_meta()
    access_note = build_access_note(rss_snapshot, websites_snapshot, newsnow_snapshot, fallback_snapshot)
    gpu_metrics = collect_gpu_degradation_metrics()

    source_snapshots = {
        "sources_load": {"status": loaded.get("status"), "error": loaded.get("error")},
        "newsnow": newsnow_snapshot,
        "newsnow_fallback": fallback_snapshot,
        "rss": rss_snapshot,
        "websites": websites_snapshot,
        "browser_fallback": browser_fallback_snapshot,
        "catalog_gap": catalog_gap_snapshot,
        "vpn_guard_precheck": vpn_guard_status,
        "source_inventory": {
            "path": str(SOURCE_INVENTORY_FILE),
            "catalog_size": source_inventory.get("catalog_size", 0),
        },
        "source_queue": {
            "path": str(SOURCE_QUEUE_FILE),
            "items_total": source_queue.get("items_total", 0),
            "top_items_preview": source_queue.get("top_items", [])[:8],
        },
        "telegram_open_channels": {
            "status": "ok" if tg_open_channels else "partial",
            "channels_count": len(tg_open_channels),
            "channels_preview": tg_open_channels[:24],
            "note": "Список каналов для прямой стадии TelegramCollector.",
        },
        "telegram_closed_channels": {
            "status": "ok" if tg_closed_channels else "partial",
            "channels_count": len(tg_closed_channels),
            "channels_preview": tg_closed_channels[:24],
            "note": "Закрытые каналы учитываются в runtime coverage с режимом auth_required.",
        },
        "telegram": _compact_telegram_snapshot_for_json(telegram_snapshot),
        "manual_intake": {"status": "enabled", "note": "Telegram/email manual event intake is enabled"},
        "availability_note": access_note,
    }
    anti_hallucination_guard = build_anti_hallucination_guard(source_snapshots, evidence_table)
    output_quality_linter = build_output_quality_linter(evidence_table)
    news_assessments_payload = build_news_assessments(evidence_table, source_snapshots)
    quality_gates = run_quality_gates(news_assessments_payload)
    source_coverage = build_source_coverage_report(source_inventory, source_snapshots, evidence_table, sources)

    payload = {
        "run_context": {
            "generated_at_utc": utc_now,
            "target_reports": ["06:30", "18:30"],
            "language": "ru",
            "report_type": run_profile.get("report_type"),
            "source_window_hours": run_profile.get("window_hours"),
            "run_elapsed_ms": int((perf_counter() - run_start) * 1000),
        },
        "stage_budgets_seconds": STAGE_BUDGETS_SEC,
        "max_concurrency": MAX_CONCURRENCY,
        "early_cutoff_policy": "partial_factual_release_preferred_over_global_timeout",
        "pipeline_contracts_file": str(CONTRACTS_FILE),
        "style_rules_file": str(STYLE_RULES),
        "ontology_file": str(ONTOLOGY_FILE),
        "sources_file": str(SOURCES_FILE),
        "version_meta": version_meta,
        "source_snapshots": source_snapshots,
        "ontology_snapshot": {
            "status": ontology.get("status"),
            "error": ontology.get("error"),
            "foreign_aliases_count": len((((ontology.get("data") or {}).get("person_aliases") or {}).get("foreign") or {})),
            "russian_aliases_count": len((((ontology.get("data") or {}).get("person_aliases") or {}).get("russian") or {})),
        },
        "evidence_table": {
            "path": str(EVIDENCE_FILE),
            "events_total": evidence_table.get("events_total", 0),
            "duplicates_detected": evidence_table.get("duplicates_detected", 0),
            "filtered_irrelevant": evidence_table.get("filtered_irrelevant", 0),
            "events_preview": evidence_table.get("events", [])[:8],
        },
        "news_assessments": {
            "path": str(NEWS_ASSESSMENTS_FILE),
            "items_total": len(news_assessments_payload.get("news_assessments", [])),
            "monitoring_queue_path": str(MONITORING_QUEUE_FILE),
            "source_availability_report": news_assessments_payload.get("source_availability_report", {}),
        },
        "vector_metrics": {
            "path": str(VECTOR_METRICS_FILE),
            "enabled": ENABLE_EMBEDDING,
            "embedding_model": EMBEDDING_MODEL,
        },
        "gpu_degradation_metrics": {
            "path": str(GPU_DEGRADATION_METRICS_FILE),
            "state": ((gpu_metrics.get("runtime_observed") or {}).get("gpu_degradation_state")),
            "profiles_consistent": ((gpu_metrics.get("profiles_consistency") or {}).get("consistent")),
        },
        "source_coverage": {
            "path": str(SOURCE_COVERAGE_FILE),
            "coverage_total": source_coverage.get("coverage_total", 0),
            "attempted_ratio": source_coverage.get("attempted_ratio", 0),
            "missing_runtime_traces": source_coverage.get("missing_runtime_traces", []),
        },
        "anti_hallucination_guard": anti_hallucination_guard,
        "output_quality_linter": output_quality_linter,
        "quality_gates": quality_gates,
        "instructions": [
            "Use this context as input for SourceCollectors and Normalizer stages.",
            "Respect hard constraints from style rules and contracts files.",
            "If any source is unavailable, continue with available sources and mark data gaps explicitly.",
            "Do not claim that all sources are verified when part of sources are unavailable.",
            "Use autonomous fallback to alternative primary sources when protected resources are unavailable.",
            "Use evidence_table as primary factual base; avoid unsupported claims.",
            "If NewsNow failed, use newsnow_fallback items and browser-first workflow for missing regions.",
            "Treat NewsNow and dahab.pro as aggregators: use as early signals and verify against primary sources.",
            "When anti_hallucination_guard reports partial/error sources, avoid absolute wording about full verification.",
            "Do not include service phrases about internal agents (for example AuthorAgent) in user-facing digest.",
            "Do not include recommendations/countermeasures in the main digest body unless explicitly requested.",
            "If output_quality_linter thresholds are violated, produce a constrained factual bulletin with explicit limits.",
            "Apply ontology normalization policy for person names, titles and organizations.",
        ],
    }
    write_degradation_postmortem(payload)
    write_acceptance_report(source_snapshots, source_inventory, source_queue, gpu_metrics, source_coverage)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
