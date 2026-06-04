#!/usr/bin/env python3
"""Сбор контекста источников для cron-запуска военно-политического дайджеста."""

from __future__ import annotations

from typing import Any, Callable

import json
import hashlib
import logging
import os
import re
import sys
import subprocess
import tempfile
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
import time
from time import perf_counter
from xml.etree import ElementTree as ET

try:
    from attribution_resolver import recover_actor_from_neighbors
    from ingress_policy import (
        build_catalog_index,
        build_priority_scores_map,
        cap_and_rank_merged_items,
        load_ingress_policy,
        source_class_for_item,
    )
    from source_retry_pass import collect_catalog_gap_content, collect_retry_targets, run_priority_retry_pass
    from vector_subagent import run_vector_stage
except ModuleNotFoundError:
    import sys

    sys.path.append(str(Path(__file__).resolve().parent))
    from attribution_resolver import recover_actor_from_neighbors
    from ingress_policy import (
        build_catalog_index,
        build_priority_scores_map,
        cap_and_rank_merged_items,
        load_ingress_policy,
        source_class_for_item,
    )
    from source_retry_pass import collect_catalog_gap_content, collect_retry_targets, run_priority_retry_pass
    from vector_subagent import run_vector_stage


logger = logging.getLogger(__name__)


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


BASE_DIR = Path("/home/maksim/.hermes/digest")
DEFAULT_SOURCES_FILE = BASE_DIR / "sources_operational_full.yaml"


def get_sources_file() -> Path:
    """Боевой каталог: HERMES_DIGEST_SOURCES_FILE или digest/sources_operational_full.yaml."""
    override = (os.environ.get("HERMES_DIGEST_SOURCES_FILE") or "").strip()
    if override:
        return Path(override)
    return DEFAULT_SOURCES_FILE
STYLE_RULES = Path("/home/maksim/.hermes/digest_style_rules.yaml")
CONTRACTS_FILE = BASE_DIR / "contracts.yaml"
ONTOLOGY_FILE = BASE_DIR / "ontology.yaml"
_NEWSNOW_SCRIPT_DEFAULT = "/home/maksim/.hermes/skills/news/newsnow_reader/scripts/read.py"
NEWSNOW_SCRIPT = Path(
    (os.environ.get("HERMES_DIGEST_NEWSNOW_SCRIPT") or "").strip() or _NEWSNOW_SCRIPT_DEFAULT
)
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
TELEGRAM_COLLECT_REPORT_FILE = RUNTIME_DIR / "telegram_collect_report_latest.json"
TME_STATIC_HTTP_TIMEOUT_SEC = _float_env("HERMES_TELEGRAM_TME_STATIC_TIMEOUT_SEC", 9.0)
_TELEGRAM_CLASS_ORDER = {"C1": 0, "C2": 1, "C3": 2, "C4": 3, "C5": 4}
LLM_SELECTION_QUEUE_FILE = RUNTIME_DIR / "llm_selection_queue.jsonl"
LLM_SELECTION_RESULTS_FILE = RUNTIME_DIR / "llm_selection_results.jsonl"
LLM_SELECTION_STATE_FILE = RUNTIME_DIR / "llm_selection_state.json"
LLM_SELECTION_DIAGNOSTICS_FILE = RUNTIME_DIR / "llm_selection_diagnostics_latest.json"
LLM_SELECTION_ERRORS_FILE = RUNTIME_DIR / "llm_selection_errors_latest.json"
DYNAMIC_KEYWORDS_FILE = RUNTIME_DIR / "dynamic_keywords_latest.json"
HYBRID_CANARY_FILE = RUNTIME_DIR / "hybrid_canary_latest.json"
BASELINE_METRICS_FILE = RUNTIME_DIR / "baseline_metrics_latest.json"

# * Source catalog — единственный источник правды (см. sources.yaml schema_version: 5).
# * Legacy-ключ source_catalog_merged поддерживается только для обратной совместимости.
SOURCE_CATALOG_KEY = "source_catalog"
SOURCE_CATALOG_LEGACY_KEY = "source_catalog_merged"

HTTP_TIMEOUT = 4
# * Таймаут HTTP для RSS-запросов (отдельно от общего HTTP_TIMEOUT): больше шансов при 503/медленных лентах.
RSS_HTTP_TIMEOUT = int(os.getenv("HERMES_DIGEST_RSS_HTTP_TIMEOUT", "8").strip() or "8")
# * Legacy defaults; runtime limits come from load_ingress_policy() / env.
RSS_ITEMS_PER_FEED = int(os.getenv("HERMES_INGRESS_ITEMS_PER_FEED_C3", "3").strip() or "3")
RSS_TOTAL_ITEMS_LIMIT = int(os.getenv("HERMES_INGRESS_MAX_MERGED_ITEMS", "350").strip() or "350")
TOP_K_ITEMS = int(os.getenv("HERMES_EVIDENCE_TOP_K", "150").strip() or "150")
LLM_DEGRADED_MIN_HYBRID = float(os.getenv("HERMES_LLM_DEGRADED_MIN_HYBRID", "0.75").strip() or "0.75")
FULLTEXT_INCLUDE_TELEGRAM = os.getenv("HERMES_FULLTEXT_INCLUDE_TELEGRAM", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
FULLTEXT_PRIORITY_BY_CLASS = os.getenv("HERMES_FULLTEXT_PRIORITY_BY_CLASS", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
EMBEDDING_FALLBACK_WARN_RATIO = float(os.getenv("HERMES_EMBEDDING_FALLBACK_WARN_RATIO", "0.4").strip() or "0.4")
VECTOR_HISTORICAL_KNN = os.getenv("HERMES_VECTOR_HISTORICAL_KNN", "1").strip().lower() not in {"0", "false", "no", "off"}
WEBSITE_ITEMS_PER_SOURCE = int(os.getenv("HERMES_WEBSITE_ITEMS_PER_SOURCE", "5").strip() or "5")
# * Макс. постов с одного TG-канала в общий пул для evidence (защита от перекоса).
TELEGRAM_POSTS_PER_CHANNEL_FOR_EVIDENCE = int(
    os.getenv("HERMES_DIGEST_TG_POSTS_PER_CHANNEL", "18").strip() or "18"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
STAGE_BUDGETS_SEC = {
    "rss": _float_env("HERMES_DIGEST_STAGE_BUDGET_RSS_SEC", 40.0),
    "newsnow": _float_env("HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC", 30.0),
    "websites": _float_env("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC", 22.0),
    "telegram": _float_env("HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC", 120.0),
    "social_browser": _float_env("HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC", 600.0),
    "fallback": _float_env("HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC", 10.0),
    "synthesis_guard": _float_env("HERMES_DIGEST_STAGE_BUDGET_SYNTHESIS_GUARD_SEC", 5.0),
    "subagents": _float_env("HERMES_DIGEST_STAGE_BUDGET_SUBAGENTS_SEC", 120.0),
    "fulltext": _float_env("HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC", 75.0),
}
MAX_CONCURRENCY = {
    "rss": int(os.getenv("HERMES_RSS_MAX_WORKERS", "4").strip() or "4"),
    "websites": int(os.getenv("HERMES_WEBSITES_MAX_WORKERS", "3").strip() or "3"),
    "social_browser": int(os.getenv("HERMES_SOCIAL_BROWSER_MAX_WORKERS", "6").strip() or "6"),
}
X_STORAGE_STATE_FILE = RUNTIME_DIR / "browser_sessions" / "x_com_storage_state.json"
WEB_RENDER_X_WAIT_SELECTOR = os.getenv(
    "HERMES_WEB_RENDER_X_WAIT_SELECTOR",
    'article[data-testid="tweet"]',
).strip() or 'article[data-testid="tweet"]'
WEB_RENDER_X_WAIT_SELECTORS = [
    s.strip()
    for s in os.getenv(
        "HERMES_WEB_RENDER_X_WAIT_SELECTORS",
        'article[data-testid="tweet"],[data-testid="primaryColumn"] article',
    ).split(",")
    if s.strip()
]
WEBSITES_PER_URL_TIMEOUT_SEC = int(os.getenv("HERMES_WEBSITES_PER_URL_TIMEOUT_SEC", "12").strip() or "12")
SOCIAL_BROWSER_ITEMS_PER_SOURCE = int(os.getenv("HERMES_SOCIAL_BROWSER_ITEMS_PER_SOURCE", "6").strip() or "6")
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
LLM_SELECTION_ENABLED = os.getenv("HERMES_LLM_SELECTION_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}
LLM_SELECTION_BATCH_SIZE = int(os.getenv("HERMES_LLM_SELECTION_BATCH_SIZE", "4").strip() or "4")
LLM_SELECTION_BATCH_TIMEOUT_SEC = int(os.getenv("HERMES_LLM_SELECTION_BATCH_TIMEOUT_SEC", "120").strip() or "120")
LLM_SELECTION_MAX_RETRIES = int(os.getenv("HERMES_LLM_SELECTION_MAX_RETRIES", "2").strip() or "2")
LLM_SELECTION_MAX_STAGE_SEC = int(os.getenv("HERMES_LLM_SELECTION_MAX_STAGE_SEC", "900").strip() or "900")
LLM_SELECTION_PARALLEL_WORKERS = max(
    1,
    int(os.getenv("HERMES_LLM_SELECTION_PARALLEL_WORKERS", "4").strip() or "4"),
)
LLM_NEEDS_REVIEW_MIN_SCORE = float(os.getenv("HERMES_LLM_NEEDS_REVIEW_MIN_SCORE", "0.55").strip() or "0.55")
STRICT_FULLTEXT_ENABLED = os.getenv("HERMES_STRICT_FULLTEXT_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}
STRICT_FULLTEXT_MIN_CHARS = int(os.getenv("HERMES_STRICT_FULLTEXT_MIN_CHARS", "280").strip() or "280")
STRICT_FULLTEXT_TIMEOUT_SEC = int(os.getenv("HERMES_STRICT_FULLTEXT_TIMEOUT_SEC", "8").strip() or "8")
STRICT_FULLTEXT_WORKERS = int(os.getenv("HERMES_STRICT_FULLTEXT_WORKERS", "4").strip() or "4")
X_FULLTEXT_MIN_CHARS = int(os.getenv("HERMES_X_FULLTEXT_MIN_CHARS", "40").strip() or "40")
X_STATUS_RENDER_WAIT_SELECTOR = os.getenv(
    "HERMES_X_STATUS_RENDER_WAIT_SELECTOR",
    'div[data-testid="tweetText"], article[data-testid="tweet"]',
).strip() or 'div[data-testid="tweetText"], article[data-testid="tweet"]'
VECTOR_CANARY_DAYS = int(os.getenv("HERMES_VECTOR_CANARY_DAYS", "5"))
VECTOR_DUP_THRESHOLD_DEFAULT = float(os.getenv("HERMES_VECTOR_THRESHOLD_DUP", "0.94"))
VECTOR_UPDATE_THRESHOLD_DEFAULT = float(os.getenv("HERMES_VECTOR_THRESHOLD_UPDATE", "0.86"))
HYBRID_INCLUDE_THRESHOLD = float(os.getenv("HERMES_HYBRID_INCLUDE_THRESHOLD", "2.5"))
HYBRID_REVIEW_THRESHOLD = float(os.getenv("HERMES_HYBRID_REVIEW_THRESHOLD", "1.0"))
HYBRID_WEIGHT_STATIC = float(os.getenv("HERMES_HYBRID_WEIGHT_STATIC", "0.8"))
HYBRID_WEIGHT_DYNAMIC = float(os.getenv("HERMES_HYBRID_WEIGHT_DYNAMIC", "1.0"))
HYBRID_WEIGHT_CONTEXT = float(os.getenv("HERMES_HYBRID_WEIGHT_CONTEXT", "1.1"))
HYBRID_WEIGHT_EMBEDDING = float(os.getenv("HERMES_HYBRID_WEIGHT_EMBEDDING", "0.8"))
HYBRID_MAX_EMBEDDING_BOOST = float(os.getenv("HERMES_HYBRID_MAX_EMBEDDING_BOOST", "1.4"))
HYBRID_CANARY_DAYS = int(os.getenv("HERMES_HYBRID_CANARY_DAYS", "14").strip() or "14")
HARD_INCLUDE_MIN_SIGNALS = int(os.getenv("HERMES_HYBRID_HARD_INCLUDE_MIN_SIGNALS", "2").strip() or "2")
RELEVANCE_KEYWORDS = (
    # * Geopolitics: EN + RU stems + translit (substring / RU lemma; no extra matcher logic)
    "ukraine",
    "ukrain",
    "ukraina",
    "украин",
    "украина",
    "israel",
    "israil",
    "izrail",
    "израил",
    "израиль",
    "iran",
    "иран",
    "иранск",
    "gaza",
    "газа",
    "hamas",
    "хамас",
    "hezbollah",
    "хезболл",
    "syria",
    "siria",
    "сирия",
    "сирий",
    "nato",
    "нато",
    "russia",
    "rossia",
    "rossi",
    "росси",
    "россия",
    "china",
    "kitai",
    "китай",
    "usa",
    "ssha",
    "сша",
    "election",
    "vybory",
    "выбор",
    "summit",
    "sammit",
    "саммит",
    "переговор",
    "sanction",
    "sankc",
    "sankci",
    "санкц",
    "military",
    "militar",
    "военн",
    "милитар",
    "defense",
    "defence",
    "oboron",
    "оборон",
    "war",
    "voyna",
    "война",
    "conflict",
    "konflikt",
    "конфликт",
    "cuba",
    "куба",
    "venezuela",
    "venezuel",
    "венесуэл",
    "taiwan",
    "tayvan",
    "тайван",
)
IRRELEVANT_KEYWORDS = (
    "la liga", "premier league", "mls", "теннис", "football", "soccer", "goal", "match",
    "спорт", "sport", "/sport/", "чемпионат", "арсенал", "барселона", "манчестер", "атланта", "цска",
)
DUPLICATE_WINDOW_HOURS = 16
# * Совпадает с policies.novelty.window_hours в contracts.yaml (12 ч daily).
SOURCE_FRESHNESS_HOURS_DAILY = 12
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
SUBJECT_GROUPS = {}  # populated from digest_geopolitical_actors when scripts on path
STANCE_KEYWORDS = {}
try:
    _SCRIPTS_FOR_ACTORS = Path(__file__).resolve().parent
    if str(_SCRIPTS_FOR_ACTORS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_FOR_ACTORS))
    from digest_geopolitical_actors import (  # noqa: E402
        STANCE_KEYWORDS as _ACTOR_STANCE,
        SUBJECT_GROUPS as _ACTOR_GROUPS,
        classify_subject_group as _classify_subject_group,
        infer_stance_type as _infer_stance_type,
    )

    SUBJECT_GROUPS = _ACTOR_GROUPS
    STANCE_KEYWORDS = _ACTOR_STANCE
except ImportError:
    SUBJECT_GROUPS = {
        "opponent": ("сша", "нато", "евросоюз"),
        "partner": ("китай", "брикс", "шос", "одкб"),
        "neutral": ("оон",),
    }
    STANCE_KEYWORDS = {
        "concern": ("обеспоко",),
        "support": ("поддерж",),
    }

    def _classify_subject_group(title: str, source_feed: str = "") -> tuple[str, str]:
        text = f"{title} {source_feed}".lower()
        for group, markers in SUBJECT_GROUPS.items():
            for marker in markers:
                if marker in text:
                    return group, marker
        return "neutral", "unspecified"

    def _infer_stance_type(title: str, subject_group: str) -> str:
        if subject_group == "opponent":
            return "concern"
        if subject_group == "partner":
            return "support"
        return "concern"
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
THESIS_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
THESIS_NOISE_MARKERS = (
    "cookie",
    "javascript",
    "subscribe",
    "подпис",
    "реклам",
    "privacy policy",
    "accept all",
)
ANCHOR_WITH_HREF_RE = re.compile(
    r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
ARTICLE_PATH_HINT_RE = re.compile(
    r"/\d{4}/\d{1,2}/\d{1,2}/|/news/|/article/|/world/|/politics/|/opinion/",
    re.IGNORECASE,
)
TASS_ARTICLE_PATH_HINT_RE = re.compile(
    r"^/(politika|ekonomika|obschestvo|proisshestviya|mezhdunarodnaya-panorama|armiya-i-opk|kultura|sport)/\d+$",
    re.IGNORECASE,
)
WEBSITE_SKIP_URL_MARKERS = (
    "#",
    "javascript:",
    "mailto:",
    "tel:",
    "/tag/",
    "/tags/",
    "/topic/",
    "/topics/",
    "/category/",
    "/categories/",
    "/privacy",
    "/terms",
    "/login",
    "/signin",
    "/signup",
    "/account",
    "/contact",
    "/about",
    "/spec/",
    "/video/",
    "/photo/",
    "/gallery/",
)
DOMAIN_ARTICLE_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "tass.ru": (
        re.compile(
            r"^/(politika|ekonomika|obschestvo|proisshestviya|mezhdunarodnaya-panorama|armiya-i-opk|kultura|sport)/\d+$",
            re.IGNORECASE,
        ),
    ),
    "whitehouse.gov": (
        re.compile(r"^/briefing-room/", re.IGNORECASE),
        re.compile(r"^/presidential-actions/", re.IGNORECASE),
        re.compile(r"^/articles/", re.IGNORECASE),
    ),
    "un.org": (
        re.compile(r"/press/", re.IGNORECASE),
        re.compile(r"/news/", re.IGNORECASE),
    ),
    "nato.int": (
        re.compile(r"^/cps/.+/natohq/news_", re.IGNORECASE),
        re.compile(r"/newsroom/", re.IGNORECASE),
    ),
    "osce.org": (
        re.compile(r"/press-releases/", re.IGNORECASE),
        re.compile(r"/secretary-general/", re.IGNORECASE),
        re.compile(r"/chairpersonship/", re.IGNORECASE),
        re.compile(r"/features/", re.IGNORECASE),
    ),
    "nytimes.com": (
        re.compile(r"^/\d{4}/\d{1,2}/\d{1,2}/", re.IGNORECASE),
        re.compile(r"^/live/\d{4}/\d{1,2}/\d{1,2}/", re.IGNORECASE),
    ),
    "cnn.com": (
        re.compile(r"^/\d{4}/\d{1,2}/\d{1,2}/", re.IGNORECASE),
        re.compile(r"^/world/live-news/", re.IGNORECASE),
    ),
    "dod.mil": (
        re.compile(r"^/News/", re.IGNORECASE),
    ),
    "centcom.mil": (
        re.compile(r"^/MEDIA/", re.IGNORECASE),
        re.compile(r"^/NEWS/", re.IGNORECASE),
    ),
}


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
    social_browser: list[dict] = []
    for entry in catalog or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("collect_enabled") is False:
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
                "fetch_profile": entry.get("fetch_profile", "static_http"),
                "geo_profile": entry.get("geo_profile"),
                "early_signal": bool(entry.get("early_signal")),
                "access_profile": entry.get("access_profile", "open"),
            })
        elif etype in {"website", "aggregator"}:
            websites.append({
                "id": entry.get("id"),
                "url": entry.get("url"),
                "name": entry.get("name"),
                "region": entry.get("region"),
                "class": entry.get("class"),
                "direction": entry.get("direction"),
                "collection_mode": entry.get("collection_mode", "http"),
                "fallback_mode": entry.get("fallback_mode"),
                "fetch_profile": entry.get("fetch_profile"),
                "early_signal": bool(entry.get("early_signal")),
                "historical_usage": float(entry.get("historical_usage", 0.5) or 0.5),
                "verification_success": float(entry.get("verification_success", 0.5) or 0.5),
            })
        elif etype == "social_browser":
            social_browser.append({
                "id": entry.get("id"),
                "url": entry.get("url"),
                "name": entry.get("name"),
                "region": entry.get("region"),
                "class": entry.get("class"),
                "platform": entry.get("platform", "x"),
                "storage_state_key": entry.get("storage_state_key", "x_com"),
                "fetch_profile": entry.get("fetch_profile", "playwright_stealth"),
                "collection_mode": entry.get("collection_mode", "http"),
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
                "early_signal": bool(entry.get("early_signal")),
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
        "social_browser": {
            "enabled": True,
            "type": "social_browser",
            "urls": social_browser,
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
        sources_file = get_sources_file()
        loaded = yaml.safe_load(sources_file.read_text(encoding="utf-8")) or {}
        catalog = (
            loaded.get(SOURCE_CATALOG_KEY)
            or loaded.get(SOURCE_CATALOG_LEGACY_KEY)
            or []
        )
        normalized_catalog = [
            normalize_catalog_entry(e) for e in catalog if isinstance(e, dict)
        ]
        # * Каталог — единственный источник правды; shim всегда строим из него.
        sources_block = _build_sources_shim_from_catalog(normalized_catalog)
        result = {
            "status": "ok",
            "sources": sources_block,
            "catalog": normalized_catalog,
            "metadata": loaded.get("metadata", {}),
            "monitoring_policy": loaded.get("monitoring_policy", {}),
        }
        for key, value in loaded.items():
            if key not in result:
                result[key] = value
        result[SOURCE_CATALOG_KEY] = normalized_catalog
        result[SOURCE_CATALOG_LEGACY_KEY] = normalized_catalog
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
    base_url = normalize_text(entry.get("base_url", ""))
    url = resolve_source_url(normalize_text(entry.get("url", "")), base_url)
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
        "base_url": base_url,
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
            "social_browser": type_counter.get("social_browser", 0),
            "aggregator": type_counter.get("aggregator", 0),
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


def _infer_telegram_handle(raw: dict) -> str:
    handle = normalize_text(raw.get("telegram_handle", "") or raw.get("handle", ""))
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"
    if handle:
        return handle
    url = normalize_text(raw.get("url", ""))
    if url:
        tail = url.rstrip("/").rsplit("/", 1)[-1]
        if tail:
            return f"@{tail}"
    return ""


def sanitize_telegram_channels(raw_channels: list, is_closed: bool = False) -> list[dict]:
    channels = []
    for idx, raw in enumerate(raw_channels or []):
        if not isinstance(raw, dict):
            continue
        handle = _infer_telegram_handle(raw)
        if not handle:
            continue
        channel_id = normalize_text(raw.get("id", "")) or f"tg_{handle.lstrip('@').lower()}"
        source_class = normalize_text(raw.get("class", "C3")).upper() or "C3"
        channels.append(
            {
                "id": channel_id,
                "telegram_handle": handle,
                "name": normalize_text(raw.get("name", "")) or handle,
                "region": normalize_text(raw.get("region", "")) or "Unknown/Unknown",
                "class": source_class,
                "source_class": source_class,
                "early_signal": bool(raw.get("early_signal")),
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
    if not is_http_url(url):
        return False, {"url": url, "error": "invalid_url_scheme"}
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


def _normalize_web_render_fetch_profile(fetch_profile: str) -> str:
    """Каталог иногда содержит collection_mode browser_chromium вместо fetch_profile."""
    try:
        from aggregators._common import normalize_web_render_fetch_profile

        return normalize_web_render_fetch_profile(fetch_profile)
    except Exception:  # noqa: BLE001
        raw = (fetch_profile or "").strip().lower()
        if raw in {"browser_chromium", "browser"}:
            return "playwright_stealth"
        return raw or "playwright_stealth"


def render_via_service(
    url: str,
    *,
    fetch_profile: str = "playwright_stealth",
    timeout_s: int = 30,
    persistent: bool = True,
    simulate_human: bool = True,
    wait_for_selector: str | None = None,
    storage_state_path: str | None = None,
) -> tuple[bool, dict]:
    """Запрос к локальному web_render. Используем httpx из dev-deps; если он
    недоступен — fallback на urllib.

    Возвращает (ok, payload). При ok=True payload содержит body=html_bytes
    для совместимости с существующими callers (extract_telegram_items_count etc).
    """
    wr_profile = _normalize_web_render_fetch_profile(fetch_profile)
    payload: dict = {
        "url": url,
        "mode": "html",
        "fetch_profile": wr_profile,
        "simulate_human": simulate_human,
        "persistent": persistent,
        "timeout_s": int(timeout_s),
    }
    if wait_for_selector:
        payload["wait_for_selector"] = wait_for_selector
    if storage_state_path:
        payload["storage_state_path"] = storage_state_path
        payload["persistent"] = False
    body_payload = json.dumps(payload).encode("utf-8")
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


def is_http_url(url: str) -> bool:
    parsed = urlparse(normalize_text(url))
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def resolve_source_url(url: str, base_url: str = "") -> str:
    """Собирает абсолютный URL из пары url + base_url (для RSS с относительным path)."""
    resolved = normalize_text(url)
    base = normalize_text(base_url)
    if not resolved:
        return ""
    if resolved.startswith(("http://", "https://")):
        return resolved
    if resolved.startswith("/") and base:
        return urljoin(base.rstrip("/") + "/", resolved.lstrip("/"))
    return resolved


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


def _x_status_id_from_url(url: str) -> str | None:
    try:
        from x_content_quality import x_status_id_from_url as _xid

        return _xid(url)
    except ImportError:
        m = re.search(r"/status/(\d+)", normalize_text(url), re.IGNORECASE)
        return m.group(1) if m else None


def sanitize_x_post_text(text: str, *, status_link: str = "") -> str:
    try:
        from x_content_quality import sanitize_x_post_text as _sanitize

        return _sanitize(text, status_link=status_link)
    except ImportError:
        return normalize_text(text)[:400]


def is_x_page_blocked_html(html: str) -> bool:
    try:
        from x_content_quality import is_x_page_blocked_html as _blocked_html

        return _blocked_html(html)
    except ImportError:
        lc = (html or "").lower()
        if "javascript is not available" not in lc:
            return False
        return "/status/" not in lc


def build_fingerprint(item: dict) -> str:
    link = normalize_text(item.get("link") or item.get("source_url") or "")
    status_id = _x_status_id_from_url(link)
    if status_id:
        return stable_hash(f"xstatus|{status_id}")
    title = normalize_text(item.get("title", "")).lower()
    pub = normalize_text(item.get("published_at", ""))
    feed = domain_of(item.get("feed", ""))
    return stable_hash(f"{title}|{pub}|{feed}")


def _semantic_tokens(text: str) -> list[str]:
    normalized = normalize_text(text).lower()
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
    return [t for t in cleaned if len(t) >= 3 and t not in TITLE_STOPWORDS]


def build_semantic_key(title: str, body: str = "", *, source_url: str = "") -> tuple[str, int]:
    status_id = _x_status_id_from_url(source_url)
    if status_id:
        return f"xst_{status_id}", 3
    # * Для коротких заголовков (особенно Telegram) приоритет у body.
    title_tokens = _semantic_tokens(title)
    body_tokens = _semantic_tokens(body)
    tokens = body_tokens + title_tokens
    tokens = [t for t in tokens if t]
    if not tokens:
        normalized = normalize_text(f"{title} {body}").lower()
        return stable_hash(normalized), 0
    # * Фиксируем 6 наиболее информативных токенов как семантический ключ.
    core = sorted(set(tokens))[:6]
    return stable_hash("|".join(core)), len(core)


def relevance_score(item: dict) -> int:
    title = normalize_text(item.get("title", ""))
    body = normalize_text(item.get("body", ""))
    feed = normalize_text(item.get("feed", ""))
    text = f"{title} {body} {feed}".lower()
    title_lc = title.lower()
    body_lc = body.lower()
    score = 0
    for kw in RELEVANCE_KEYWORDS:
        if kw in body_lc:
            score += 2
        elif kw in title_lc or kw in text:
            score += 1
    if "reuters" in text or "bbc" in text or "aljazeera" in text or "nyt" in text:
        score += 1
    link = (item.get("link") or "").lower()
    # * Telegram-посты оцениваются по full-text; короткий title не должен отсеивать пост.
    if "t.me/" in link:
        if body and len(body) >= 40:
            score = max(score, 2)
        else:
            score = max(score, 1)
    return score


def load_dynamic_keywords(now_dt: datetime | None = None) -> dict:
    now_dt = now_dt or datetime.now(timezone.utc)
    payload = {
        "status": "missing",
        "keywords": [],
        "keywords_map": {},
        "expires_at_utc": None,
        "generated_at_utc": None,
    }
    if not DYNAMIC_KEYWORDS_FILE.exists():
        return payload
    try:
        raw = json.loads(DYNAMIC_KEYWORDS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        payload["status"] = f"invalid:{type(exc).__name__}"
        return payload
    keywords = []
    for row in (raw.get("keywords") or []):
        if not isinstance(row, dict):
            continue
        keyword = normalize_text(str(row.get("keyword", "")).lower())
        if len(keyword) < 3:
            continue
        keywords.append(
            {
                "keyword": keyword,
                "weight": max(0.05, min(1.0, float(row.get("weight", 0.5) or 0.5))),
                "lang": normalize_text(str(row.get("lang", "other")).lower()) or "other",
                "support_count": int(row.get("support_count", 1) or 1),
            }
        )
    expires_at = parse_published_at_to_utc(raw.get("expires_at_utc"))
    status = "ok"
    if expires_at and expires_at < now_dt:
        status = "expired"
    payload.update(
        {
            "status": status,
            "keywords": keywords,
            "keywords_map": {k["keyword"]: k for k in keywords},
            "expires_at_utc": raw.get("expires_at_utc"),
            "generated_at_utc": raw.get("generated_at_utc"),
        }
    )
    return payload


_HIT_COUNTER: Callable[[str, str], int] | None = None


def _count_keyword_hits(text: str, keyword: str) -> int:
    if not text or not keyword:
        return 0
    global _HIT_COUNTER
    if _HIT_COUNTER is None:
        try:
            from hybrid_lemmatizer import make_hit_counter

            _HIT_COUNTER = make_hit_counter()
        except Exception:  # noqa: BLE001
            _HIT_COUNTER = lambda t, k: t.count(k) if t and k else 0
    return int(_HIT_COUNTER(text, keyword))


def _compute_static_keyword_score(title_lc: str, body_lc: str, feed_lc: str) -> tuple[float, int]:
    score = 0.0
    hits = 0
    for kw in RELEVANCE_KEYWORDS:
        title_hits = _count_keyword_hits(title_lc, kw)
        body_hits = _count_keyword_hits(body_lc, kw)
        feed_hits = _count_keyword_hits(feed_lc, kw)
        if title_hits > 0:
            score += HYBRID_WEIGHT_STATIC * 1.2
            hits += 1
        if body_hits > 0:
            score += HYBRID_WEIGHT_STATIC * 1.0
            hits += 1
        elif feed_hits > 0:
            score += HYBRID_WEIGHT_STATIC * 0.5
            hits += 1
    return round(score, 3), hits


def _compute_dynamic_keyword_score(title_lc: str, body_lc: str, dynamic_keywords: dict) -> tuple[float, int, list[str]]:
    score = 0.0
    hits = 0
    matched: list[str] = []
    strong_stems = (
        "milit", "defen", "war", "conflict", "sanction", "nato", "army", "оруж", "арм",
        "санкц", "переговор", "эскалац", "конфликт", "оборон", "ракет", "удар", "боев",
    )
    for row in (dynamic_keywords.get("keywords") or []):
        kw = row.get("keyword")
        if not kw:
            continue
        weight = float(row.get("weight", 0.5) or 0.5)
        support_count = int(row.get("support_count", 1) or 1)
        if support_count < 2 and not any(stem in kw for stem in strong_stems):
            continue
        title_hits = _count_keyword_hits(title_lc, kw)
        body_hits = _count_keyword_hits(body_lc, kw)
        if title_hits == 0 and body_hits == 0:
            continue
        boost = (1.4 * title_hits) + (1.1 * body_hits)
        score += HYBRID_WEIGHT_DYNAMIC * min(1.2, weight * boost)
        hits += int(title_hits + body_hits)
        matched.append(kw)
    return round(min(2.5, score), 3), hits, matched[:12]


def _compute_context_bonus(title_lc: str, body_lc: str, feed_lc: str) -> tuple[float, int]:
    text = f"{title_lc} {body_lc} {feed_lc}"
    geo_hits = sum(1 for kw in ("ukraine", "russia", "israel", "iran", "nato", "eu", "china", "сша", "нато", "евросоюз") if kw in text)
    military_hits = sum(1 for kw in ("military", "defense", "war", "conflict", "army", "оруж", "арм", "боев", "санкц", "переговор") if kw in text)
    context_pairs = min(geo_hits, military_hits)
    if context_pairs <= 0:
        return 0.0, 0
    bonus = min(2.4, context_pairs * HYBRID_WEIGHT_CONTEXT * 0.8)
    return round(bonus, 3), context_pairs


def _compute_noise_penalty(title_lc: str, body_lc: str, feed_lc: str) -> tuple[float, int]:
    text = f"{title_lc} {body_lc} {feed_lc}"
    noise_hits = sum(1 for token in IRRELEVANT_KEYWORDS if token in text)
    if noise_hits <= 0:
        return 0.0, 0
    penalty = min(2.0, noise_hits * 0.7)
    return round(penalty, 3), noise_hits


def classify_hybrid_score(hybrid_score: float, strong_signals: int) -> str:
    # * Одно слабое совпадение не может дать auto-include.
    if strong_signals >= HARD_INCLUDE_MIN_SIGNALS and hybrid_score >= HYBRID_INCLUDE_THRESHOLD:
        return "include"
    if hybrid_score >= HYBRID_REVIEW_THRESHOLD:
        return "review"
    return "exclude"


def compute_hybrid_relevance(item: dict, dynamic_keywords: dict, embedding_boost: float = 0.0) -> dict:
    try:
        from prefilter_translate import hybrid_match_fields

        title_raw, body_raw, feed_raw = hybrid_match_fields(item)
    except ImportError:
        title_raw = normalize_text(item.get("title", ""))
        body_raw = normalize_text(item.get("body", ""))
        feed_raw = normalize_text(item.get("source_feed") or item.get("feed", ""))
    title_lc = title_raw.lower()
    body_lc = body_raw.lower()
    feed_lc = feed_raw.lower()
    static_score, static_hits = _compute_static_keyword_score(title_lc, body_lc, feed_lc)
    dynamic_score, dynamic_hits, dynamic_matched = _compute_dynamic_keyword_score(title_lc, body_lc, dynamic_keywords)
    context_bonus, context_pairs = _compute_context_bonus(title_lc, body_lc, feed_lc)
    noise_penalty, noise_hits = _compute_noise_penalty(title_lc, body_lc, feed_lc)
    emb_part = min(HYBRID_MAX_EMBEDDING_BOOST, max(0.0, embedding_boost) * HYBRID_WEIGHT_EMBEDDING)
    score = static_score + dynamic_score + context_bonus + emb_part - noise_penalty
    score = round(max(0.0, score), 3)
    strong_signals = int((1 if static_score >= 1.1 else 0) + (1 if dynamic_score >= 1.1 else 0) + (1 if context_bonus >= 0.7 else 0) + (1 if emb_part >= 0.6 else 0))
    return {
        "hybrid_score": score,
        "decision": classify_hybrid_score(score, strong_signals),
        "strong_signals": strong_signals,
        "components": {
            "static_keyword_score": static_score,
            "dynamic_keyword_score": dynamic_score,
            "context_bonus": context_bonus,
            "embedding_boost": round(emb_part, 3),
            "noise_penalty": noise_penalty,
        },
        "hits": {
            "static": static_hits,
            "dynamic": dynamic_hits,
            "context_pairs": context_pairs,
            "noise": noise_hits,
            "dynamic_matched_keywords": dynamic_matched,
        },
    }


def is_irrelevant_item(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('body', '')} {item.get('link', '')} {item.get('feed', '')}".lower()
    return any(token in text for token in IRRELEVANT_KEYWORDS)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _llm_selector_payload(candidates: list[dict]) -> list[dict]:
    payload: list[dict] = []
    for c in candidates:
        payload.append(
            {
                "candidate_id": c.get("candidate_id"),
                "title": c.get("title"),
                "body": c.get("body"),
                "source_url": c.get("source_url"),
                "source_feed": c.get("source_feed"),
                "published_at": c.get("published_at"),
                "source_role": c.get("source_role"),
            }
        )
    return payload


def _process_llm_selection_batch(
    batch: list[dict],
    *,
    selector_script: Path,
) -> tuple[dict[str, dict], list[dict], bool]:
    """Один batch LLM-selection; возвращает decisions, errors, batch_ok."""
    decisions: dict[str, dict] = {}
    selection_errors: list[dict] = []
    if not batch:
        return decisions, selection_errors, True
    payload = {"candidates": _llm_selector_payload([r.get("candidate") or {} for r in batch])}
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as tmp:
        json.dump(payload, tmp, ensure_ascii=False)
        tmp_path = tmp.name
    batch_ok = False
    try:
        batch_candidates = _llm_selector_payload([r.get("candidate") or {} for r in batch])
        parsed: dict = {}
        rows: list = []
        try:
            from llm_candidate_selector import select_candidates

            parsed = select_candidates(batch_candidates)
            rows = parsed.get("decisions") if isinstance(parsed, dict) else []
        except Exception as inproc_exc:  # noqa: BLE001
            proc = subprocess.run(
                [sys.executable, str(selector_script), "--input", tmp_path],
                capture_output=True,
                text=True,
                timeout=max(20, LLM_SELECTION_BATCH_TIMEOUT_SEC),
                cwd=str(BASE_DIR.parent),
            )
            raw = (proc.stdout or "").strip()
            parsed = json.loads(raw) if raw else {}
            rows = parsed.get("decisions") if isinstance(parsed, dict) else []
            if proc.returncode != 0:
                selection_errors.append(
                    {
                        "batch_size": len(batch),
                        "returncode": proc.returncode,
                        "stderr": (proc.stderr or "")[:500],
                        "stdout": raw[:500],
                        "inproc_error": str(inproc_exc)[:300],
                    }
                )
        if str(parsed.get("status", "")) == "ok" and isinstance(rows, list) and rows:
            for row in rows:
                if not isinstance(row, dict):
                    continue
                cid = str(row.get("candidate_id") or "")
                if cid:
                    decisions[cid] = row
            batch_ok = True
        else:
            selection_errors.append(
                {
                    "batch_size": len(batch),
                    "error": str(parsed.get("error") or "batch_not_ok"),
                    "status": parsed.get("status"),
                }
            )
    except Exception as batch_exc:  # noqa: BLE001
        selection_errors.append({"batch_size": len(batch), "error": f"{type(batch_exc).__name__}: {batch_exc}"})
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return decisions, selection_errors, batch_ok


def run_llm_selection_queue(candidates: list[dict]) -> dict:
    started = perf_counter()
    skipped_seen_llm = 0
    try:
        from ingress_seen import filter_candidates_by_seen

        candidates, skipped_seen_llm = filter_candidates_by_seen(candidates)
    except Exception:  # noqa: BLE001
        pass
    state = {
        "enabled": bool(LLM_SELECTION_ENABLED),
        "status": "disabled" if not LLM_SELECTION_ENABLED else "pending",
        "candidates_total": len(candidates),
        "ingress_skipped_seen_llm": skipped_seen_llm,
        "processed": 0,
        "llm_included": 0,
        "llm_excluded": 0,
        "llm_needs_review": 0,
        "llm_errors": 0,
        "retries_total": 0,
        "queue_lag_sec": 0.0,
        "selection_stage_ms": 0,
        "fallback_used": False,
    }
    if not candidates:
        state["status"] = "ok"
        LLM_SELECTION_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "ok", "decisions": {}, "metrics": state}
    queue_rows = []
    queue_state_by_id: dict[str, dict] = {}
    for c in candidates:
        row = {
            "candidate_id": c.get("candidate_id"),
            "status": "pending",
            "attempts": 0,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "candidate": {
                "candidate_id": c.get("candidate_id"),
                "title": c.get("title"),
                "body": c.get("body"),
                "source_url": c.get("source_url"),
                "source_feed": c.get("source_feed"),
                "published_at": c.get("published_at"),
                "source_role": c.get("source_role"),
            },
        }
        queue_rows.append(row)
        queue_state_by_id[str(c.get("candidate_id") or "")] = row
    _write_jsonl(LLM_SELECTION_QUEUE_FILE, queue_rows)
    LLM_SELECTION_RESULTS_FILE.write_text("", encoding="utf-8")
    if not LLM_SELECTION_ENABLED:
        state["fallback_used"] = True
        state["selection_stage_ms"] = int((perf_counter() - started) * 1000)
        LLM_SELECTION_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        LLM_SELECTION_DIAGNOSTICS_FILE.write_text(json.dumps({"status": "disabled", "state": state}, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "disabled", "decisions": {}, "metrics": state}

    selector_script = BASE_DIR / "scripts" / "llm_candidate_selector.py"
    selection_errors: list[dict] = []
    decisions: dict[str, dict] = {}
    pending = list(queue_rows)
    stage_deadline = time.time() + max(30, LLM_SELECTION_MAX_STAGE_SEC)
    batch_size = max(1, LLM_SELECTION_BATCH_SIZE)

    def _record_decision(row: dict) -> None:
        cid = str(row.get("candidate_id") or "")
        if not cid:
            return
        decisions[cid] = row
        if cid in queue_state_by_id:
            queue_state_by_id[cid]["status"] = "done"
        state["processed"] += 1
        label = str(row.get("relevance_label") or "")
        if label == "include":
            state["llm_included"] += 1
        elif label == "exclude":
            state["llm_excluded"] += 1
        else:
            state["llm_needs_review"] += 1
        _append_jsonl(LLM_SELECTION_RESULTS_FILE, row)

    while pending and time.time() < stage_deadline:
        wave = pending[: batch_size * LLM_SELECTION_PARALLEL_WORKERS]
        pending = pending[len(wave) :]
        batches = [wave[i : i + batch_size] for i in range(0, len(wave), batch_size)]
        for row in wave:
            cid = str(row.get("candidate_id") or "")
            if cid in queue_state_by_id:
                queue_state_by_id[cid]["status"] = "running"
        with ThreadPoolExecutor(max_workers=LLM_SELECTION_PARALLEL_WORKERS) as pool:
            futures = {
                pool.submit(_process_llm_selection_batch, batch, selector_script=selector_script): batch
                for batch in batches
            }
            for future in as_completed(futures):
                if time.time() > stage_deadline:
                    pending = wave + pending
                    break
                batch = futures[future]
                batch_decisions, batch_errors, batch_ok = future.result()
                selection_errors.extend(batch_errors)
                if batch_decisions:
                    for row in batch_decisions.values():
                        _record_decision(row)
                if batch_ok:
                    continue
                state["llm_errors"] += 1
                state["fallback_used"] = True
                for row in batch:
                    row["status"] = "retry_exhausted"
                    cid = str(row.get("candidate_id") or "")
                    if cid in queue_state_by_id:
                        queue_state_by_id[cid]["status"] = "retry_exhausted"
                    _append_jsonl(
                        LLM_SELECTION_RESULTS_FILE,
                        {
                            "candidate_id": row.get("candidate_id"),
                            "relevance_label": "needs_review",
                            "relevance_score": 0.0,
                            "confidence": 0.0,
                            "topic_tags": [],
                            "reason_short": "llm_retry_exhausted",
                        },
                    )

    # * Догоняем кандидатов без decision (частичный JSON от delegate).
    missing_rows = [r for r in queue_rows if str(r.get("candidate_id") or "") not in decisions]
    for row in missing_rows:
        if time.time() > stage_deadline:
            break
        single_dec, errs, ok = _process_llm_selection_batch([row], selector_script=selector_script)
        selection_errors.extend(errs)
        if ok:
            for dec in single_dec.values():
                _record_decision(dec)

    if pending:
        state["fallback_used"] = True
        state["llm_errors"] += len(pending)
        for row in pending:
            cid = str(row.get("candidate_id") or "")
            if cid in queue_state_by_id:
                queue_state_by_id[cid]["status"] = "failed"
    state["queue_lag_sec"] = round(max(0.0, time.time() - stage_deadline), 3) if pending else 0.0
    state["selection_stage_ms"] = int((perf_counter() - started) * 1000)
    state["status"] = "degraded" if state["fallback_used"] else "ok"
    LLM_SELECTION_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_jsonl(LLM_SELECTION_QUEUE_FILE, list(queue_state_by_id.values()))
    LLM_SELECTION_DIAGNOSTICS_FILE.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "status": state["status"],
                "metrics": state,
                "decisions_total": len(decisions),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    if selection_errors:
        LLM_SELECTION_ERRORS_FILE.write_text(
            json.dumps(
                {
                    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                    "errors": selection_errors[:20],
                    "errors_total": len(selection_errors),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return {"status": state["status"], "decisions": decisions, "metrics": state}


def hydrate_candidates_full_text(
    candidates: list[dict],
    budget_sec: float,
    *,
    catalog_index: dict | None = None,
    ingress_policy: Any | None = None,
) -> tuple[list[dict], dict]:
    started = perf_counter()
    metrics = {
        "enabled": bool(STRICT_FULLTEXT_ENABLED),
        "candidates_total": len(candidates),
        "attempted": 0,
        "enriched": 0,
        "failed": 0,
        "budget_exhausted": False,
        "cutoff_reason": None,
        "fulltext_skipped_low_priority": 0,
        "ingress_skipped_fulltext": 0,
        "stage_elapsed_ms": 0,
    }
    if not STRICT_FULLTEXT_ENABLED or not candidates:
        metrics["stage_elapsed_ms"] = int((perf_counter() - started) * 1000)
        return candidates, metrics

    policy = ingress_policy or load_ingress_policy()
    idx = catalog_index or {}
    deadline = perf_counter() + max(5.0, budget_sec)
    out = [dict(c) for c in candidates]
    if policy.fulltext_priority_by_class and idx:
        class_rank = {"C1": 0, "C2": 1, "C3": 2, "C4": 3, "C5": 4}

        def _prio(row: dict) -> tuple:
            cls = source_class_for_item(row, idx)
            return (
                class_rank.get(cls, 3),
                -float(row.get("keyword_relevance_score", 0.0) or 0.0),
            )

        out.sort(key=_prio)

    def _fetch_one(row: dict) -> tuple[str, str]:
        url = str(row.get("source_url") or "")
        if not url:
            return "", "missing_url"
        min_chars = STRICT_FULLTEXT_MIN_CHARS
        if _is_x_status_url(url):
            min_chars = X_FULLTEXT_MIN_CHARS
            text, err = _fetch_x_status_full_text(
                url,
                timeout_s=max(12, STRICT_FULLTEXT_TIMEOUT_SEC + 8),
            )
            if text and len(text) >= min_chars:
                return text, ""
            if err and err != "too_short":
                return "", err
        ok, response = fetch_with_render(
            url,
            fetch_profile="auto",
            timeout_sec=max(3, STRICT_FULLTEXT_TIMEOUT_SEC),
            render_timeout_s=max(8, STRICT_FULLTEXT_TIMEOUT_SEC + 4),
        )
        if not ok:
            return "", str(response.get("error", "fetch_failed"))
        body = response.get("body", b"")
        if not body:
            return "", "empty_body"
        html = body.decode("utf-8", errors="ignore")
        if is_x_page_blocked_html(html):
            return "", "x_js_wall"
        if _is_x_status_url(url):
            try:
                from x_content_quality import extract_x_tweet_text_from_html

                text = extract_x_tweet_text_from_html(html) or html_to_text(html)[:8000]
            except ImportError:
                text = html_to_text(html)[:8000]
            text = sanitize_x_post_text(text, status_link=url, max_chars=8000)
        else:
            text = html_to_text(html)[:8000]
        if len(text) < min_chars:
            return "", "too_short"
        return text, ""

    # * Строго идем по ссылке RSS-новости и извлекаем полный текст до LLM-гейта.
    max_workers = max(1, min(STRICT_FULLTEXT_WORKERS, 8))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {}
        for row_idx, row in enumerate(out):
            if perf_counter() > deadline:
                metrics["budget_exhausted"] = True
                metrics["cutoff_reason"] = "fulltext_stage_budget_exhausted"
                metrics["fulltext_skipped_low_priority"] = max(0, len(out) - row_idx)
                break
            try:
                from ingress_seen import is_seen

                if is_seen(
                    row.get("source_url"),
                    published_at=row.get("published_at"),
                    title=row.get("title"),
                ):
                    metrics["ingress_skipped_fulltext"] = int(metrics.get("ingress_skipped_fulltext", 0)) + 1
                    continue
            except Exception:  # noqa: BLE001
                pass
            role = row.get("source_role")
            if role == "telegram" and not (policy.fulltext_include_telegram or FULLTEXT_INCLUDE_TELEGRAM):
                continue
            if role == "telegram":
                body = normalize_text(row.get("body") or "")
                if len(body) >= STRICT_FULLTEXT_MIN_CHARS:
                    row["full_text_extracted"] = True
                    continue
            if not row.get("source_url"):
                continue
            metrics["attempted"] += 1
            futures[pool.submit(_fetch_one, row)] = row_idx
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                text, err = fut.result()
            except Exception as exc:  # noqa: BLE001
                text, err = "", f"exception:{type(exc).__name__}"
            if text:
                out[idx]["body"] = text
                out[idx]["full_text"] = text
                out[idx]["title"] = text[:400] if _is_x_status_url(str(out[idx].get("source_url") or "")) else out[idx].get("title")
                out[idx]["full_text_extracted"] = True
                metrics["enriched"] += 1
            else:
                out[idx]["full_text_extracted"] = False
                out[idx]["full_text_error"] = err
                metrics["failed"] += 1

    metrics["stage_elapsed_ms"] = int((perf_counter() - started) * 1000)
    return out, metrics


def parse_rss_bytes(data: bytes) -> list[dict]:
    items: list[dict] = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return items

    for node in root.findall(".//item"):
        description = normalize_text(node.findtext("description"))
        content_encoded = normalize_text(node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded"))
        body = description or content_encoded
        items.append(
            {
                "title": normalize_text(node.findtext("title")),
                "link": normalize_text(node.findtext("link")),
                "published_at": normalize_text(node.findtext("pubDate")),
                "body": body,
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
                "body": normalize_text(
                    node.findtext("atom:summary", default="", namespaces=ns)
                    or node.findtext("atom:content", default="", namespaces=ns)
                ),
            }
        )
    return items


def collect_single_feed(
    url: str,
    timeout_sec: int,
    fetch_profile: str = "static_http",
    *,
    items_limit: int | None = None,
) -> dict:
    """Загрузка одной RSS-ленты с коротким повтором при 502/503/504."""
    max_retries = max(0, int(os.environ.get("RSS_FEED_RETRY_COUNT", "3")))
    ok_response: dict | None = None
    profile = normalize_text(fetch_profile) or "static_http"
    render_timeout = max(timeout_sec, int(os.environ.get("RSS_RENDER_TIMEOUT_SEC", "35")))
    for attempt in range(max_retries + 1):
        if profile == "static_http":
            ok, response = http_get(url, timeout_sec=timeout_sec)
        else:
            ok, response = fetch_with_render(
                url,
                fetch_profile=profile,
                timeout_sec=timeout_sec,
                render_timeout_s=render_timeout,
            )
        if ok and not response.get("body"):
            ok = False
            response = {**response, "error": "empty_response_body"}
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
    limit = max(1, int(items_limit if items_limit is not None else RSS_ITEMS_PER_FEED))
    picked = []
    for item in parsed_items[:limit]:
        if item.get("title") and item.get("link"):
            picked.append({"feed": url, **item})
    return {"ok": True, "url": url, "items": picked}


def collect_rss_snapshot(
    feeds: list,
    budget_sec: float,
    *,
    feed_class_map: dict[str, str] | None = None,
    items_per_feed_by_class: dict[str, int] | None = None,
) -> dict:
    start = perf_counter()
    normalized_feeds = []
    for idx, feed in enumerate(feeds or []):
        if isinstance(feed, dict):
            url = normalize_text(feed.get("url", ""))
            if not url:
                continue
            source_id = normalize_text(feed.get("id", "")) or stable_hash(url)
            fetch_profile = normalize_text(feed.get("fetch_profile", "static_http")) or "static_http"
        else:
            url = normalize_text(feed)
            if not url:
                continue
            source_id = stable_hash(url)
            fetch_profile = "static_http"
        normalized_feeds.append(
            {
                "source_id": source_id,
                "url": url,
                "fetch_profile": fetch_profile,
            }
        )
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

    class_map = feed_class_map or {}
    per_class_limits = items_per_feed_by_class or {}

    def _items_limit_for_entry(entry: dict) -> int:
        sid = str(entry.get("source_id") or "")
        cls = str(class_map.get(sid, "C3")).upper()
        return int(per_class_limits.get(cls, RSS_ITEMS_PER_FEED))

    per_request_timeout = max(2, int(min(RSS_HTTP_TIMEOUT, budget_sec / max(len(normalized_feeds), 1))))
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY["rss"]) as pool:
        futures = {
            pool.submit(
                collect_single_feed,
                entry["url"],
                per_request_timeout,
                entry.get("fetch_profile", "static_http"),
                items_limit=_items_limit_for_entry(entry),
            ): entry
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
            for it in result.get("items", []):
                row = dict(it)
                row["source_id"] = feed_entry.get("source_id")
                snapshot["items"].append(row)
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

    snapshot["dropped_count"] = 0
    snapshot["ingress_cap_deferred"] = True

    if snapshot["feeds_failed"]:
        try:
            RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            fail_path = RUNTIME_DIR / "rss_feed_failures_latest.json"
            fail_path.write_text(
                json.dumps(
                    {
                        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                        "feeds_failed": snapshot["feeds_failed"],
                        "feeds_ok": snapshot["feeds_ok"],
                        "feeds_total": snapshot["feeds_total"],
                        "errors": snapshot.get("errors", []),
                        "per_source_failed": [
                            p for p in snapshot.get("per_source", []) if p.get("status") != "ok"
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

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

    per_url_budget = max(8, int(budget_sec / max(len(normalized_urls), 1)))
    timeout_sec = max(
        WEBSITES_PER_URL_TIMEOUT_SEC,
        8,
        int(min(25, per_url_budget)),
    )

    fetch_profile_map: dict[str, str] = {}
    fallback_mode_map: dict[str, str] = {}
    for raw in urls or []:
        if isinstance(raw, dict) and raw.get("url"):
            fetch_profile_map[raw["url"]] = raw.get("fetch_profile") or ""
            fallback_mode_map[raw["url"]] = raw.get("fallback_mode") or ""
    for entry in normalized_urls:
        url = entry["url"]
        prof = fetch_profile_map.get(url)
        if prof:
            entry["fetch_profile"] = prof
        fb = fallback_mode_map.get(url)
        if fb:
            entry["fallback_mode"] = fb

    needs_vpn = any(
        (fetch_profile_map.get(e["url"]) in {"playwright_stealth_geo"})
        or (fallback_mode_map.get(e["url"]) == "vpn_first")
        for e in normalized_urls
    )
    if needs_vpn:
        try:
            run_vpn_guard_precheck()
        except Exception:  # noqa: BLE001
            pass

    website_page_cache_hits = 0

    def _probe_one(entry: dict) -> tuple[bool, dict]:
        prof = entry.get("fetch_profile") or "auto"
        url = entry["url"]
        ok, response = fetch_with_render(
            url, fetch_profile=prof, timeout_sec=timeout_sec, render_timeout_s=20,
        )
        err = str(response.get("error") or "")
        if not ok and err.startswith("http_error:403") and prof in {
            "auto",
            "playwright_stealth",
            "playwright_stealth_geo",
            "static_http",
        }:
            ok, response = fetch_with_render(
                url,
                fetch_profile="flaresolverr",
                timeout_sec=max(timeout_sec, 15),
                render_timeout_s=30,
            )
        return ok, response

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
                html_body = response.get("body", b"")
                site_items: list[dict] = []
                try:
                    from website_page_cache import lookup_cached_items, store_cached_items

                    cached_items = lookup_cached_items(url, html_body)
                    if cached_items is not None:
                        site_items = cached_items
                        website_page_cache_hits += 1
                    else:
                        site_items = extract_recent_items_from_website_html(
                            source_url=url,
                            html_bytes=html_body,
                            limit=WEBSITE_ITEMS_PER_SOURCE,
                        )
                        store_cached_items(url, html_body, site_items)
                except Exception:  # noqa: BLE001
                    site_items = extract_recent_items_from_website_html(
                        source_url=url,
                        html_bytes=html_body,
                        limit=WEBSITE_ITEMS_PER_SOURCE,
                    )
                results.append(
                    {
                        "source_id": entry["source_id"],
                        "url": url,
                        "reachable": True,
                        "status_code": response.get("status_code"),
                        "items": site_items,
                    }
                )
            else:
                failed += 1
                results.append({"source_id": entry["source_id"], "url": url, "reachable": False, "error": response.get("error")})
    status = "ok" if failed == 0 else ("error" if failed == len(normalized_urls) else "partial")
    return {
        "status": status,
        "checked": len(results),
        "failed": failed,
        "website_page_cache_hits": website_page_cache_hits,
        "results": results,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": budget_exhausted,
        "cutoff_reason": cutoff_reason,
        "items": [
            item
            for r in results
            for item in (r.get("items") or [])
        ],
        "per_source": [
            {
                "source_id": r.get("source_id"),
                "url": r.get("url"),
                "attempted": True,
                "status": "ok" if r.get("reachable") else "error",
                "items_count": len(r.get("items") or []) if r.get("reachable") else 0,
                "error": r.get("error"),
            }
            for r in results
        ],
    }


def _resolve_x_storage_state_path(entry: dict) -> str | None:
    key = normalize_text(entry.get("storage_state_key", "x_com"))
    if key == "x_com" and X_STORAGE_STATE_FILE.is_file():
        return str(X_STORAGE_STATE_FILE)
    alt = RUNTIME_DIR / "browser_sessions" / f"{key}_storage_state.json"
    if alt.is_file():
        return str(alt)
    wr = Path("/home/maksim/.hermes/services/web_render/profiles/x.com.state.json")
    if wr.is_file():
        return str(wr)
    return None


def _default_x_storage_state_path() -> str | None:
    return _resolve_x_storage_state_path({"storage_state_key": "x_com"})


def _is_x_status_url(url: str) -> bool:
    return bool(_x_status_id_from_url(url))


def _prune_legacy_cluster_semantic_keys(seen_semantic: dict) -> dict:
    """Удаляет ошибочные cluster_* ключи из seen_semantic (legacy vector clustering)."""
    if not seen_semantic:
        return seen_semantic
    return {k: v for k, v in seen_semantic.items() if not str(k).startswith("cluster_")}


def _fetch_x_status_full_text(url: str, *, timeout_s: int) -> tuple[str, str]:
    """Полный текст поста X со страницы /status/ через web_render + cookies."""
    state = _default_x_storage_state_path()
    if not state:
        return "", "x_storage_state_missing"
    ok, response = render_via_service(
        url,
        fetch_profile="playwright_stealth",
        timeout_s=max(15, timeout_s),
        persistent=False,
        simulate_human=True,
        wait_for_selector=X_STATUS_RENDER_WAIT_SELECTOR,
        storage_state_path=state,
    )
    if not ok:
        return "", str(response.get("error", "render_failed"))
    body = response.get("body", b"") or b""
    html = body.decode("utf-8", errors="ignore")
    if is_x_page_blocked_html(html):
        return "", "x_js_wall"
    try:
        from x_content_quality import extract_x_tweet_text_from_html, sanitize_x_post_text

        text = extract_x_tweet_text_from_html(html)
        text = sanitize_x_post_text(
            text or html_to_text(html)[:8000],
            status_link=url,
            max_chars=8000,
        )
    except ImportError:
        text = sanitize_x_post_text(html_to_text(html)[:8000], status_link=url, max_chars=8000)
    if len(text) < X_FULLTEXT_MIN_CHARS:
        return "", "too_short"
    return text[:8000], ""


def normalize_x_profile_url(url: str) -> str:
    """Нормализует URL профиля X к ленте https://x.com/{handle}."""
    raw = normalize_text(url)
    if not raw:
        return raw
    for pattern in (
        r"https?://(?:mobile\.)?x\.com/([^/?#]+)",
        r"https?://twitter\.com/([^/?#]+)",
    ):
        m = re.match(pattern, raw, re.IGNORECASE)
        if not m:
            continue
        handle = m.group(1).strip()
        if handle.lower() in {"home", "search", "i", "intent", "share", "hashtag"}:
            continue
        if "/status/" in raw.lower():
            return raw
        return f"https://x.com/{handle}"
    return raw


def _normalize_x_status_href(href: str) -> str | None:
    """Приводит href поста X к каноническому https://x.com/{handle}/status/{id}."""
    raw = normalize_text(href).split("?")[0].rstrip("/")
    if not raw or "/status/" not in raw.lower():
        return None
    if raw.endswith("/analytics") or raw.endswith("/photo") or raw.endswith("/video"):
        raw = raw.rsplit("/", 1)[0]
    m = re.match(
        r"https?://(?:x|twitter)\.com/([^/]+)/status/(\d+)",
        raw,
        re.IGNORECASE,
    )
    if m:
        handle, status_id = m.group(1), m.group(2)
        return f"https://x.com/{handle}/status/{status_id}"
    m = re.match(r"/([^/]+)/status/(\d+)", raw, re.IGNORECASE)
    if m:
        handle, status_id = m.group(1), m.group(2)
        if handle.lower() in {"home", "search", "i", "intent", "share", "hashtag"}:
            return None
        return f"https://x.com/{handle}/status/{status_id}"
    return None


def _iter_x_status_href_spans(raw: str) -> list[tuple[str, int]]:
    """Собирает уникальные ссылки на посты и позиции href в HTML для извлечения title."""
    spans: list[tuple[str, int]] = []
    seen: set[str] = set()
    patterns = (
        r'href="(https?://(?:x|twitter)\.com/[^"/]+/status/\d+[^"]*)"',
        r"href='(https?://(?:x|twitter)\.com/[^'/]+/status/\d+[^']*)'",
        r'href="(/[^"/]+/status/\d+[^"]*)"',
        r"href='(/[^'/]+/status/\d+[^']*)'",
    )
    for pattern in patterns:
        for m in re.finditer(pattern, raw, re.IGNORECASE):
            link = _normalize_x_status_href(m.group(1))
            if not link or link in seen:
                continue
            seen.add(link)
            spans.append((link, m.start()))
    return spans


def _x_timeline_item_from_chunk(chunk: str, link: str, profile_url: str, source_id: str) -> dict:
    try:
        from x_content_quality import extract_x_tweet_text_from_html

        raw = extract_x_tweet_text_from_html(chunk) or _telegram_html_fragment_to_title(chunk)
    except ImportError:
        raw = _telegram_html_fragment_to_title(chunk)
    title = sanitize_x_post_text(raw, status_link=link)
    if not title or len(title) < 8:
        title = f"X post {link.rsplit('/', 1)[-1]}"
    return {
        "title": title,
        "body": title,
        "link": link,
        "published_at": "",
        "feed": profile_url,
        "source_collector": "social_browser_x",
        "social_source_id": source_id,
    }


def parse_x_timeline_html_items(
    html_bytes: bytes,
    profile_url: str,
    *,
    source_id: str,
    limit: int,
) -> list[dict]:
    """Извлекает посты X из HTML таймлайна (data-testid=tweet или /status/ ссылки)."""
    raw = (html_bytes or b"").decode("utf-8", errors="ignore")
    if not raw:
        return []
    if is_x_page_blocked_html(raw):
        return []
    items: list[dict] = []
    seen_links: set[str] = set()

    parts = re.split(r'<article[^>]+data-testid="tweet"', raw, flags=re.IGNORECASE)
    for part in parts[1:]:
        if len(items) >= limit:
            break
        link: str | None = None
        for pattern in (
            r'href="(https?://(?:x|twitter)\.com/[^"/]+/status/\d+[^"]*)"',
            r'href="(/[^"/]+/status/\d+[^"]*)"',
        ):
            m = re.search(pattern, part, re.IGNORECASE)
            if m:
                link = _normalize_x_status_href(m.group(1))
                if link:
                    break
        if not link or link in seen_links:
            continue
        seen_links.add(link)
        items.append(_x_timeline_item_from_chunk(part[:4000], link, profile_url, source_id))
    if items:
        return items[:limit]

    for link, pos in _iter_x_status_href_spans(raw):
        if len(items) >= limit:
            break
        if link in seen_links:
            continue
        seen_links.add(link)
        chunk_start = max(0, pos - 800)
        chunk = raw[chunk_start : pos + 3500]
        items.append(_x_timeline_item_from_chunk(chunk, link, profile_url, source_id))
    return items[:limit]


def collect_social_browser_snapshot(urls: list[dict], budget_sec: float) -> dict:
    """Сбор постов X/Twitter через web_render + storage_state."""
    start = perf_counter()
    session_path = str(X_STORAGE_STATE_FILE) if X_STORAGE_STATE_FILE.is_file() else None
    wr_fallback = Path("/home/maksim/.hermes/services/web_render/profiles/x.com.state.json")
    if not session_path and wr_fallback.is_file():
        session_path = str(wr_fallback)
    session_available = bool(session_path)
    results: list[dict] = []
    failed = 0
    budget_exhausted = False
    cutoff_reason = None
    if not urls:
        return {
            "status": "ok",
            "checked": 0,
            "failed": 0,
            "results": [],
            "snapshot_status": "ok",
            "session_available": session_available,
            "stage_elapsed_ms": 0,
            "budget_exhausted": False,
            "cutoff_reason": None,
            "items": [],
            "per_source": [],
        }
    per_source_timeout = max(15, int(min(45, budget_sec / max(len(urls), 1))))

    def _fetch_one(entry: dict) -> tuple[dict, bool, list[dict], str | None]:
        raw_url = normalize_text(entry.get("url", ""))
        url = normalize_x_profile_url(raw_url) or raw_url
        sid = normalize_text(entry.get("id", "")) or stable_hash(url)
        state = _resolve_x_storage_state_path(entry) or session_path
        if not state:
            return entry, False, [], "x_storage_state_missing"
        wait_selectors = WEB_RENDER_X_WAIT_SELECTORS or [WEB_RENDER_X_WAIT_SELECTOR]
        last_err: str | None = None
        for attempt in range(2):
            if attempt > 0:
                time.sleep(2.5)
            items: list[dict] = []
            for wait_sel in wait_selectors + [None]:
                ok, response = render_via_service(
                    url,
                    fetch_profile=normalize_text(entry.get("fetch_profile", "playwright_stealth"))
                    or "playwright_stealth",
                    timeout_s=per_source_timeout,
                    persistent=False,
                    simulate_human=True,
                    wait_for_selector=wait_sel,
                    storage_state_path=state,
                )
                if not ok:
                    last_err = str(response.get("error", "render_failed"))
                    continue
                body_bytes = response.get("body", b"") or b""
                if is_x_page_blocked_html(body_bytes.decode("utf-8", errors="ignore")):
                    last_err = "x_js_wall"
                    continue
                items = parse_x_timeline_html_items(
                    body_bytes,
                    url,
                    source_id=sid,
                    limit=SOCIAL_BROWSER_ITEMS_PER_SOURCE,
                )
                if items:
                    return entry, True, items, None
                last_err = "no_tweets_in_dom"
            if last_err not in {"no_tweets_in_dom", "x_js_wall"}:
                break
        if last_err in {"no_tweets_in_dom", "x_js_wall"}:
            return entry, True, [], last_err
        return entry, False, [], last_err or "render_failed"

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY["social_browser"]) as pool:
        futures = {pool.submit(_fetch_one, e): e for e in urls if isinstance(e, dict) and e.get("url")}
        for future in as_completed(futures):
            entry, ok, items, err = future.result()
            url = entry.get("url", "")
            sid = entry.get("id", "")
            if ok and items:
                results.append({"source_id": sid, "url": url, "reachable": True, "items": items})
            elif ok and not items and err == "no_tweets_in_dom":
                results.append(
                    {
                        "source_id": sid,
                        "url": url,
                        "reachable": True,
                        "items": [],
                        "error": "no_tweets_in_dom",
                        "status_note": "ok_empty",
                    }
                )
            else:
                failed += 1
                results.append(
                    {
                        "source_id": sid,
                        "url": url,
                        "reachable": bool(ok),
                        "items": items,
                        "error": err or "no_tweets_in_dom",
                    }
                )
            if perf_counter() - start > budget_sec:
                budget_exhausted = True
                cutoff_reason = "social_browser_stage_budget_exhausted"
                break
    status = "ok" if failed == 0 else ("error" if failed == len(results) else "partial")
    return {
        "status": status,
        "snapshot_status": "ok" if session_available else "partial",
        "session_available": session_available,
        "checked": len(results),
        "failed": failed,
        "results": results,
        "stage_elapsed_ms": int((perf_counter() - start) * 1000),
        "budget_exhausted": budget_exhausted,
        "cutoff_reason": cutoff_reason,
        "items": [item for r in results for item in (r.get("items") or [])],
        "per_source": [
            {
                "source_id": r.get("source_id"),
                "url": r.get("url"),
                "attempted": True,
                "status": (
                    "ok"
                    if r.get("items")
                    else ("ok_empty" if r.get("status_note") == "ok_empty" else ("partial" if r.get("reachable") else "error"))
                ),
                "items_count": len(r.get("items") or []),
                "error": r.get("error"),
                "session_used": session_available,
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
                "body": raw_text,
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
        body = title
        if not title:
            title = f"Пост {msg_id}"
        items.append(
            {
                "title": title,
                "body": body,
                "link": link,
                "published_at": published_at,
                "feed": feed_url,
                "source_collector": "telegram_tme_static",
                "telegram_source_id": source_id,
                "telegram_handle": handle,
            }
        )
    return items


def _is_candidate_article_url(base_domain: str, href: str) -> bool:
    h = (href or "").strip().lower()
    if not h:
        return False
    if any(marker in h for marker in WEBSITE_SKIP_URL_MARKERS):
        return False
    parsed = urlparse(h)
    if parsed.scheme not in {"http", "https"}:
        return False
    if parsed.netloc and parsed.netloc.lower() != base_domain:
        return False
    path = (parsed.path or "").lower()
    if not path or path == "/":
        return False
    base_no_www = base_domain.lower().removeprefix("www.")
    for domain_key, patterns in DOMAIN_ARTICLE_PATTERNS.items():
        if domain_key in base_no_www:
            return any(p.search(path) for p in patterns)
    if "tass.ru" in base_no_www:
        return bool(TASS_ARTICLE_PATH_HINT_RE.search(path))
    if ARTICLE_PATH_HINT_RE.search(path):
        return True
    slug = path.rsplit("/", 1)[-1]
    if len(path.split("/")) >= 3 and "-" in slug and len(slug) >= 8:
        return True
    return False


def extract_recent_items_from_website_html(source_url: str, html_bytes: bytes, limit: int) -> list[dict]:
    raw_html = (html_bytes or b"").decode("utf-8", errors="ignore")
    if not raw_html or limit <= 0:
        return []
    base = urlparse(source_url)
    base_domain = (base.netloc or "").lower()
    found: list[dict] = []
    seen_links: set[str] = set()
    for match in ANCHOR_WITH_HREF_RE.finditer(raw_html):
        href_raw = normalize_text(match.group(1))
        if not href_raw:
            continue
        absolute = urljoin(source_url, href_raw)
        absolute = normalize_text(absolute.split("#", 1)[0])
        if absolute in seen_links:
            continue
        if not _is_candidate_article_url(base_domain, absolute):
            continue
        title_raw = html_to_text(match.group(2))
        title = normalize_text(title_raw)[:320]
        if len(title) < 24:
            continue
        seen_links.add(absolute)
        found.append(
            {
                "title": title,
                "body": title,
                "link": absolute,
                "published_at": "",
                "feed": source_url,
                "source_collector": "website_frontpage",
            }
        )
        if len(found) >= limit:
            break
    return found


def merge_rss_and_telegram_news_items(rss_items: list[dict], telegram_items: list[dict]) -> list[dict]:
    """Объединяет RSS и Telegram, убирает дубликаты по ссылке (cap — в cap_and_rank_merged_items)."""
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
    return merged


def apply_ingress_cap_to_merged_items(
    items: list[dict],
    *,
    catalog: list[dict],
    source_queue: dict,
    ingress_policy: Any | None = None,
) -> tuple[list[dict], dict]:
    """Dedup links + per-source/global caps from ingress policy."""
    policy = ingress_policy or load_ingress_policy()
    catalog_index = build_catalog_index(catalog)
    priority_map = build_priority_scores_map(source_queue)
    capped, metrics = cap_and_rank_merged_items(
        items,
        catalog_index,
        policy,
        priority_scores=priority_map,
        relevance_score_fn=relevance_score,
    )
    return capped, metrics


def _compact_items_snapshot_for_json(snap: dict, *, preview_limit: int = 12) -> dict:
    """Сжимает snapshot с массивом items для cron stdout (полные данные — в runtime/)."""
    out = {k: v for k, v in snap.items() if k != "items"}
    n_items = snap.get("items") or []
    out["items_total"] = len(n_items)
    out["items_preview"] = [
        {
            "link": i.get("link"),
            "title": (i.get("title") or "")[:160],
            "source_id": i.get("source_id"),
        }
        for i in n_items[:preview_limit]
    ]
    slim_rows = []
    for row in out.get("per_source", []) or []:
        r = {k: v for k, v in row.items() if k != "items"}
        r["items_count"] = len(row.get("items") or [])
        slim_rows.append(r)
    if slim_rows:
        out["per_source"] = slim_rows
    return out


def _compact_telegram_snapshot_for_json(snap: dict) -> dict:
    """Убирает полные тексты постов из JSON-отчёта (данные уже в evidence/rss)."""
    return _compact_items_snapshot_for_json(snap, preview_limit=16)


def compact_source_snapshots_for_cron(snapshots: dict) -> dict:
    """Компактное представление source_snapshots для cron Script Output."""
    if not isinstance(snapshots, dict):
        return snapshots
    compactors = {
        "rss": _compact_items_snapshot_for_json,
        "websites": _compact_items_snapshot_for_json,
        "newsnow": _compact_items_snapshot_for_json,
        "newsnow_fallback": _compact_items_snapshot_for_json,
        "browser_fallback": _compact_items_snapshot_for_json,
        "social_browser": _compact_items_snapshot_for_json,
        "telegram": _compact_telegram_snapshot_for_json,
    }
    out: dict = {}
    for key, val in snapshots.items():
        if isinstance(val, dict) and key in compactors:
            out[key] = compactors[key](val)
        elif isinstance(val, dict) and "items" in val:
            out[key] = _compact_items_snapshot_for_json(val)
        else:
            out[key] = val
    return out


_INGEST_QUEUE_CRON_KEYS = frozenset(
    {
        "enabled",
        "mode",
        "phase",
        "batches",
        "claimed_total",
        "normalized_total",
        "dedup_skipped",
        "failed_batches",
        "candidates_total",
        "pending_left",
        "drained",
        "processing",
        "processed",
        "failed",
        "queue_path",
        "staging_path",
        "candidates_path",
        "note",
        "queue_stats_before",
        "queue_stats_after",
        "queue_stats_after_worker",
        "enqueue_error",
        "worker_error",
        "filter_metrics",
        "error",
    }
)


def _json_default(obj: object) -> object:
    """Fallback для json.dumps: datetime, Path и прочие нестандартные типы."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, set):
        return list(obj)
    isoformat = getattr(obj, "isoformat", None)
    if callable(isoformat):
        try:
            return isoformat()
        except Exception:  # noqa: BLE001
            pass
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def sanitize_for_json(obj: object) -> object:
    """Рекурсивно приводит структуру к JSON-сериализуемому виду (cron summary)."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, set):
        return [sanitize_for_json(x) for x in obj]
    if isinstance(obj, tuple):
        return [sanitize_for_json(x) for x in obj]
    if isinstance(obj, list):
        return [sanitize_for_json(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    isoformat = getattr(obj, "isoformat", None)
    if callable(isoformat):
        try:
            return isoformat()
        except Exception:  # noqa: BLE001
            pass
    return str(obj)


def _compact_ingest_queue_for_cron(iq: dict) -> dict:
    if not isinstance(iq, dict):
        return {}
    return {k: iq[k] for k in _INGEST_QUEUE_CRON_KEYS if k in iq}


def build_cron_stdout_summary(payload: dict) -> dict:
    """Сводка для cron: метрики и пути к артефактам без тяжёлых тел источников."""
    keep_keys = (
        "ingest_queue",
        "run_context",
        "stage_budgets_seconds",
        "max_concurrency",
        "early_cutoff_policy",
        "pipeline_contracts_file",
        "style_rules_file",
        "ontology_file",
        "sources_file",
        "source_catalog_size",
        "version_meta",
        "ontology_snapshot",
        "evidence_table",
        "news_assessments",
        "vector_metrics",
        "gpu_degradation_metrics",
        "source_coverage",
        "anti_hallucination_guard",
        "output_quality_linter",
        "quality_gates",
        "instructions",
    )
    summary = {k: payload[k] for k in keep_keys if k in payload}
    if "ingest_queue" in summary:
        summary["ingest_queue"] = _compact_ingest_queue_for_cron(summary["ingest_queue"])
    if "source_snapshots" in payload:
        summary["source_snapshots"] = compact_source_snapshots_for_cron(payload["source_snapshots"])
    summary["runtime_artifacts"] = {
        "evidence_table": str(EVIDENCE_FILE),
        "news_assessments": str(NEWS_ASSESSMENTS_FILE),
        "source_inventory": str(SOURCE_INVENTORY_FILE),
        "source_coverage": str(SOURCE_COVERAGE_FILE),
        "digest_draft": str(RUNTIME_DIR / "digest_draft_latest.json"),
        "editorial_chain": str(RUNTIME_DIR / "editorial_chain_latest.json"),
        "military_digest_prompt": str(PROMPT_FILE),
    }
    iq = payload.get("ingest_queue") if isinstance(payload.get("ingest_queue"), dict) else {}
    if iq.get("phase") == "audit_only":
        ingest_note = str(
            iq.get("note")
            or "Ingest queue audit-only; set HERMES_DIGEST_INGEST_QUEUE_MODE=worker for full pipeline."
        )
    elif iq.get("phase") in {"candidates_ready", "ingest_worker"}:
        ingest_note = (
            f"Ingest worker: batches={iq.get('batches', 0)}, "
            f"candidates={iq.get('candidates_total', 0)}, pending_left={iq.get('pending_left', 0)}. "
            "Evidence = merged collect + queue candidates → vector → hybrid → LLM."
        )
    else:
        ingest_note = "Evidence from collect → hybrid → llm_selection on merged candidates."
    summary["cron_stdout_note"] = (
        "Full source bodies are stored under digest/runtime/. "
        "Use read_file on runtime_artifacts paths when composing the digest. "
        + ingest_note
    )
    return summary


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
    ok, response = http_get(url, timeout_sec=max(3.0, TME_STATIC_HTTP_TIMEOUT_SEC))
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
    if news_items:
        page_status = "ok"
        page_error = None
    elif items_count > 0:
        page_status = "partial"
        page_error = "empty_or_unparsable_channel_page"
    else:
        page_status = "partial"
        page_error = "empty_or_unparsable_channel_page"
    return {
        **base_row,
        "url": url,
        "status": page_status,
        "items_count": items_count,
        "items": news_items,
        "error": page_error,
        "fallback_used": "tme_static",
    }


def _telegram_channel_sort_key(channel: dict) -> tuple:
    cls = normalize_text(channel.get("class") or channel.get("source_class", "C9")).upper()
    class_rank = _TELEGRAM_CLASS_ORDER.get(cls, 9)
    early_rank = 0 if channel.get("early_signal") else 1
    return (class_rank, early_rank, normalize_text(channel.get("name", "")))


def _dedupe_telegram_channels(channels: list[dict]) -> list[dict]:
    best_by_handle: dict[str, dict] = {}
    for channel in channels:
        handle = normalize_text(channel.get("telegram_handle", "")).lower()
        if not handle:
            continue
        prev = best_by_handle.get(handle)
        if prev is None:
            best_by_handle[handle] = channel
            continue
        prev_cls = _TELEGRAM_CLASS_ORDER.get(
            normalize_text(prev.get("class") or prev.get("source_class", "C9")).upper(),
            9,
        )
        new_cls = _TELEGRAM_CLASS_ORDER.get(
            normalize_text(channel.get("class") or channel.get("source_class", "C9")).upper(),
            9,
        )
        if new_cls < prev_cls:
            best_by_handle[handle] = channel
        elif new_cls == prev_cls and channel.get("early_signal") and not prev.get("early_signal"):
            best_by_handle[handle] = channel
    return list(best_by_handle.values())


def _sort_telegram_channels_for_collect(channels: list[dict]) -> list[dict]:
    return sorted(channels, key=_telegram_channel_sort_key)


def _telegram_skipped_budget_row(channel: dict) -> dict:
    handle = normalize_text(channel.get("telegram_handle", ""))
    cid = normalize_text(channel.get("id", "")) or f"tg_{handle.lstrip('@').lower()}"
    return {
        "source_id": cid,
        "telegram_handle": handle,
        "attempted_at": datetime.now(timezone.utc).isoformat(),
        "attempted": False,
        "status": "skipped_budget",
        "items_count": 0,
        "items": [],
        "error": "telegram_stage_budget_exhausted",
        "fallback_used": "none",
    }


def _build_telegram_collect_report(snapshot: dict) -> dict:
    per_source = snapshot.get("per_source") or []
    summary = {"ok": 0, "partial": 0, "error": 0, "skipped_budget": 0, "mtproto_fail": 0, "static_only": 0}
    per_channel: list[dict] = []
    for row in per_source:
        st = str(row.get("status") or "error")
        if st in summary:
            summary[st] += 1
        if row.get("mtproto_error"):
            summary["mtproto_fail"] += 1
        if row.get("fallback_used") == "tme_static" and st == "ok":
            summary["static_only"] += 1
        items = row.get("items") or []
        per_channel.append(
            {
                "source_id": row.get("source_id"),
                "telegram_handle": row.get("telegram_handle"),
                "status": st,
                "items_count": int(row.get("items_count", 0) or 0),
                "parsed_items": len(items) if isinstance(items, list) else 0,
                "fallback_used": row.get("fallback_used"),
                "mtproto_error": row.get("mtproto_error"),
                "error": row.get("error"),
            }
        )
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "channels_total": len(per_source),
        "budget_exhausted": bool(snapshot.get("budget_exhausted")),
        "cutoff_reason": snapshot.get("cutoff_reason"),
        "mtproto_active": snapshot.get("mtproto_active"),
        "stage_elapsed_ms": snapshot.get("stage_elapsed_ms"),
        "summary": summary,
        "per_channel": per_channel,
    }


def _write_telegram_collect_report(snapshot: dict) -> None:
    report = _build_telegram_collect_report(snapshot)
    TELEGRAM_COLLECT_REPORT_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _telegram_availability_detail(telegram: dict) -> str:
    summary = telegram.get("collect_summary") or {}
    ok_n = int(summary.get("ok", 0) or 0)
    partial_n = int(summary.get("partial", 0) or 0)
    err_n = int(summary.get("error", 0) or 0)
    skipped_n = int(summary.get("skipped_budget", 0) or 0)
    parts = [f"Telegram: {ok_n} ok"]
    if partial_n:
        parts.append(f"{partial_n} partial")
    if err_n:
        parts.append(f"{err_n} error")
    if skipped_n:
        parts.append(f"{skipped_n} пропущены по бюджету")
    if telegram.get("budget_exhausted"):
        parts.append("бюджет стадии исчерпан")
    return ", ".join(parts) + "."


def collect_telegram_snapshot(channels: list[dict], budget_sec: float) -> dict:
    start = perf_counter()
    per_source = []
    total_items = 0
    errors = 0
    cutoff_reason = None
    if not channels:
        empty = {
            "status": "ok",
            "checked": 0,
            "failed": 0,
            "items_total": 0,
            "items": [],
            "per_source": [],
            "stage_elapsed_ms": 0,
            "budget_exhausted": False,
            "cutoff_reason": None,
            "collect_summary": {},
        }
        _write_telegram_collect_report(empty)
        return empty
    channels = _sort_telegram_channels_for_collect(_dedupe_telegram_channels(channels))
    mtproto_client = _resolve_mtproto_client()
    budget_limit = max(budget_sec, 60)
    # ! MTProto клиент НЕ thread-safe (один Pyrogram loop). Если активен —
    # ! идём последовательно, чтобы не ловить race на event loop.
    if mtproto_client is not None:
        for idx, channel in enumerate(channels):
            if perf_counter() - start > budget_limit:
                cutoff_reason = "telegram_stage_budget_exhausted"
                for skipped in channels[idx:]:
                    per_source.append(_telegram_skipped_budget_row(skipped))
                break
            row = _fetch_telegram_one(channel, mtproto_client)
            per_source.append(row)
            total_items += int(row.get("items_count", 0) or 0)
            if row.get("status") == "error":
                errors += 1
    else:
        max_workers = min(10, max(3, len(channels)))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_fetch_telegram_one, channel, None): channel
                for channel in channels
            }
            for future in as_completed(futures):
                if perf_counter() - start > budget_limit:
                    cutoff_reason = "telegram_stage_budget_exhausted"
                row = future.result()
                per_source.append(row)
                total_items += int(row.get("items_count", 0) or 0)
                if row.get("status") == "error":
                    errors += 1
            if cutoff_reason:
                done_handles = {
                    normalize_text(r.get("telegram_handle", "")).lower()
                    for r in per_source
                }
                for channel in channels:
                    handle = normalize_text(channel.get("telegram_handle", "")).lower()
                    if handle and handle not in done_handles:
                        per_source.append(_telegram_skipped_budget_row(channel))
    status = "ok"
    if errors and errors == len(per_source):
        status = "error"
    elif errors or any(
        it.get("status") in ("partial", "skipped_budget") for it in per_source
    ):
        status = "partial"
    flat_items: list[dict] = []
    for row in per_source:
        for it in row.get("items") or []:
            if isinstance(it, dict) and it.get("link"):
                flat_items.append(it)
    snapshot = {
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
    report = _build_telegram_collect_report(snapshot)
    snapshot["collect_summary"] = report.get("summary", {})
    _write_telegram_collect_report(snapshot)
    return snapshot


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
        etype = normalize_text(entry.get("type", "")).lower()
        mode = normalize_text(entry.get("collection_mode", "http"))
        if etype == "manual" or mode == "manual":
            continue
        attempted_at = datetime.now(timezone.utc).isoformat()
        try:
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
            if not is_http_url(target_url):
                per_source.append(
                    {
                        "source_id": sid,
                        "url": target_url,
                        "attempted_at": attempted_at,
                        "attempted": True,
                        "status": "error",
                        "items_count": 0,
                        "error": "invalid_url_scheme",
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
        except Exception as exc:  # noqa: BLE001
            per_source.append(
                {
                    "source_id": sid,
                    "url": surl or None,
                    "attempted_at": attempted_at,
                    "attempted": True,
                    "status": "error",
                    "items_count": 0,
                    "error": f"{type(exc).__name__}: {exc}",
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
    recovered_items: list[dict] = []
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
            parsed = {}
            try:
                parsed = json.loads((proc.stdout or "").strip() or "{}")
            except Exception:  # noqa: BLE001
                parsed = {}
            fallback_items = []
            for it in (parsed.get("items") or []):
                if not isinstance(it, dict):
                    continue
                title = normalize_text(it.get("title", ""))
                link = normalize_text(it.get("link", ""))
                if not title or not link:
                    continue
                fallback_items.append(
                    {
                        "title": title,
                        "link": link,
                        "published_at": "",
                        "feed": normalize_text(parsed.get("final_url") or url),
                        "source_collector": "browser_fallback_search",
                    }
                )
            recovered_items.extend(fallback_items)
            attempts.append(
                {
                    "url": url,
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "parsed_ok": bool(parsed),
                    "challenge_detected": bool(parsed.get("challenge_detected")),
                    "human_check_attempted": bool(parsed.get("human_check_attempted")),
                    "human_check_verified": bool(parsed.get("human_check_verified")),
                    "search_used": bool(parsed.get("search_used")),
                    "items_collected": len(fallback_items),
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
        "items": recovered_items,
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
        loaded["seen_semantic"] = _prune_legacy_cluster_semantic_keys(loaded.get("seen_semantic", {}))
        return loaded
    except Exception:  # noqa: BLE001
        return {"seen_fingerprints": {}, "seen_semantic": {}, "updated_at": None}


def save_event_cache(cache: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    payload = dict(cache)
    payload["seen_semantic"] = _prune_legacy_cluster_semantic_keys(payload.get("seen_semantic", {}))
    CACHE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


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


def _pick_evidence_cluster_primary(cluster_items: list[dict]) -> dict:
    """Выбор primary в кластере: X status (xst_*) предпочтительнее агрегаторов с тем же embedding."""
    xst_items = [it for it in cluster_items if str(it.get("semantic_key") or "").startswith("xst_")]
    pool = xst_items if xst_items else cluster_items
    return max(
        pool,
        key=lambda it: (
            float(it.get("hybrid_relevance_score", 0.0) or 0.0),
            it.get("_published_dt") or datetime.min.replace(tzinfo=timezone.utc),
        ),
    )


def _text_token_jaccard(a: str, b: str) -> float:
    import re

    tok = lambda s: {w for w in re.findall(r"[\w\u0400-\u04ff]{3,}", (s or "").lower()) if len(w) >= 3}
    ta, tb = tok(a), tok(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, len(ta | tb))


def _cluster_has_novelty_vs_previous(primary: dict, prev_sem: dict, *, max_overlap: float = 0.85) -> bool:
    prev_blob = " ".join(
        [
            str(prev_sem.get("title") or ""),
            str(prev_sem.get("body_excerpt") or prev_sem.get("body") or "")[:600],
        ]
    )
    cur_blob = " ".join([str(primary.get("title") or ""), str(primary.get("body") or "")[:600]])
    return _text_token_jaccard(prev_blob, cur_blob) < max_overlap


def _build_cluster_variants(cluster_items: list[dict], primary: dict) -> list[dict]:
    variants: list[dict] = []
    primary_body = str(primary.get("body") or "")[:300]
    for it in cluster_items:
        if it is primary:
            continue
        body = str(it.get("body") or "").strip()
        if not body:
            continue
        if _text_token_jaccard(primary_body, body[:300]) >= 0.92:
            continue
        variants.append(
            {
                "title": str(it.get("title") or "")[:300],
                "body_excerpt": body[:500],
                "source_url": str(it.get("source_url") or "")[:500],
                "source_role": str(it.get("source_role") or "primary")[:80],
                "hybrid_relevance_score": float(it.get("hybrid_relevance_score", 0.0) or 0.0),
            }
        )
    return variants[:6]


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


def build_candidates_from_items(
    items: list[dict],
    run_profile: dict,
    *,
    catalog: list[dict] | None = None,
    ingress_policy: Any | None = None,
) -> tuple[list[dict], dict]:
    """Фильтры окна/шума, hydrate fulltext — этап до vector/LLM/evidence."""
    now_dt = datetime.now(timezone.utc)
    filtered_irrelevant = 0
    filtered_out_of_window = 0
    window_hours = int(run_profile.get("window_hours", SOURCE_FRESHNESS_HOURS_DAILY))
    cutoff_dt = now_dt - timedelta(hours=window_hours)
    candidates: list[dict] = []
    for item in items or []:
        if is_irrelevant_item(item):
            filtered_irrelevant += 1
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
        semantic_key, semantic_strength = build_semantic_key(
            item.get("title", ""),
            item.get("body", ""),
            source_url=primary_url or source_url or "",
        )
        enriched = {
            "candidate_id": build_fingerprint(item),
            "title": item.get("title"),
            "body": item.get("body") or "",
            "source_url": primary_url,
            "source_url_original": source_url,
            "source_feed": item.get("feed"),
            "published_at": item.get("published_at"),
            "_published_dt": published_dt,
            "fingerprint": build_fingerprint(item),
            "semantic_key": semantic_key,
            "semantic_strength": semantic_strength,
            "source_role": source_role,
            "clickthrough_verified": clickthrough_verified,
            "keyword_relevance_score": relevance_score(item),
        }
        candidates.append(enriched)
    policy = ingress_policy or load_ingress_policy(run_profile)
    catalog_index = build_catalog_index(catalog or [])
    candidates, fulltext_metrics = hydrate_candidates_full_text(
        candidates,
        STAGE_BUDGETS_SEC.get("fulltext", 60.0),
        catalog_index=catalog_index,
        ingress_policy=policy,
    )
    for item in candidates:
        item["keyword_relevance_score"] = relevance_score(
            {
                "title": item.get("title", ""),
                "body": item.get("body", ""),
                "feed": item.get("source_feed", ""),
                "link": item.get("source_url", ""),
            }
        )
    filter_metrics = {
        "filtered_irrelevant": filtered_irrelevant,
        "filtered_out_of_window": filtered_out_of_window,
        "fulltext_extraction": fulltext_metrics,
        "candidates_after_filters": len(candidates),
        "window_hours": window_hours,
    }
    return candidates, filter_metrics


def build_evidence_table_from_candidates(
    candidates: list[dict],
    run_profile: dict,
    *,
    filter_metrics: dict | None = None,
) -> dict:
    """Vector → hybrid → LLM → events; запись evidence_table_latest.json."""
    ingress_seen_index: dict | None = None
    ingress_skipped_candidates = 0
    try:
        from ingress_seen import filter_candidates_by_seen, load_seen_index, skip_seen_enabled

        if skip_seen_enabled():
            ingress_seen_index = load_seen_index()
            candidates, ingress_skipped_candidates = filter_candidates_by_seen(
                candidates,
                index=ingress_seen_index,
            )
    except Exception:  # noqa: BLE001
        pass
    if filter_metrics is not None:
        filter_metrics["ingress_skipped_seen_candidates"] = ingress_skipped_candidates
    try:
        from telegram_storyline_merge import merge_telegram_storyline_bursts

        candidates, tg_merged = merge_telegram_storyline_bursts(candidates)
        if filter_metrics is not None and tg_merged:
            filter_metrics["telegram_storyline_merged_groups"] = tg_merged
    except Exception:  # noqa: BLE001
        pass
    try:
        from prefilter_translate import apply_prefilter_translations

        apply_prefilter_translations(candidates, filter_metrics=filter_metrics)
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        if filter_metrics is not None:
            filter_metrics["prefilter_translate"] = {"enabled": False, "error": str(exc)[:200]}
    cache = load_event_cache()
    seen = cache.get("seen_fingerprints", {})
    seen_semantic = cache.get("seen_semantic", {})
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    evidence_events: list[dict] = []
    duplicates = 0
    semantic_duplicates = 0
    filtered_irrelevant = int((filter_metrics or {}).get("filtered_irrelevant", 0) or 0)
    filtered_out_of_window = int((filter_metrics or {}).get("filtered_out_of_window", 0) or 0)
    filtered_by_llm = 0
    filtered_by_prefilter = 0
    window_hours = int(run_profile.get("window_hours", SOURCE_FRESHNESS_HOURS_DAILY))
    dynamic_keywords = load_dynamic_keywords(now_dt)
    fulltext_metrics = (filter_metrics or {}).get("fulltext_extraction") or {}
    ingress_policy = load_ingress_policy(run_profile)
    evidence_top_k = int(ingress_policy.evidence_top_k)
    thresholds_state = load_vector_thresholds_state(EMBEDDING_MODEL)
    threshold_dup = float(thresholds_state.get("threshold_dup", VECTOR_DUP_THRESHOLD_DEFAULT))
    threshold_update = float(thresholds_state.get("threshold_update", VECTOR_UPDATE_THRESHOLD_DEFAULT))
    if str(run_profile.get("report_type", "")).startswith("weekly"):
        threshold_dup = float(
            os.getenv("HERMES_VECTOR_THRESHOLD_DUP_WEEKLY", str(ingress_policy.vector_threshold_dup_weekly))
        )
    stage_check = ensure_embedding_stage_dispatch()
    vector_events: list[dict] = []
    try:
        from prefilter_translate import vector_match_fields

        for c in candidates:
            payload = vector_match_fields(c)
            payload["event_id"] = f"ev_{c['semantic_key']}"
            vector_events.append(payload)
    except ImportError:
        vector_events = [{"event_id": f"ev_{c['semantic_key']}", **c} for c in candidates]
    vector_stage = run_vector_stage(
        events=vector_events,
        lmstudio_base_url=EMBEDDING_BASE_URL,
        embedding_model=EMBEDDING_MODEL,
        timeout_sec=EMBEDDING_TIMEOUT_SEC,
        retries=EMBEDDING_RETRIES,
        threshold_dup=threshold_dup,
        threshold_update=threshold_update,
        enable=ENABLE_EMBEDDING,
        historical_knn=ingress_policy.vector_historical_knn and VECTOR_HISTORICAL_KNN,
        historical_window_hours=ingress_policy.vector_historical_window_hours,
        historical_top_k=ingress_policy.vector_historical_top_k,
    )
    vector_fallback_reason = None
    if not vector_stage.get("ok"):
        vector_fallback_reason = vector_stage.get("reason") or vector_stage.get("embedding_error")
    vector_cluster_map = {}
    duplicate_flags = {}
    neighbors_map = {}
    embedding_boost_by_candidate: dict[str, float] = {}
    if vector_stage.get("ok"):
        vector_cluster_map = vector_stage.get("clustering", {}).get("cluster_of", {})
        duplicate_flags = vector_stage.get("clustering", {}).get("duplicate_flags", {})
        neighbors_map = vector_stage.get("clustering", {}).get("neighbors", {})
        for item in candidates:
            event_id = f"ev_{item['semantic_key']}"
            neighbors = neighbors_map.get(event_id, []) or []
            if not neighbors:
                embedding_boost_by_candidate[str(item.get("candidate_id") or "")] = 0.0
                continue
            mean_sim = sum(float(n.get("similarity", 0.0) or 0.0) for n in neighbors) / max(1, len(neighbors))
            embedding_boost_by_candidate[str(item.get("candidate_id") or "")] = max(0.0, mean_sim * 1.1)

    prefilter_include: list[dict] = []
    prefilter_review: list[dict] = []
    prefilter_exclude: list[dict] = []
    for item in candidates:
        cid = str(item.get("candidate_id") or "")
        hybrid = compute_hybrid_relevance(
            item=item,
            dynamic_keywords=dynamic_keywords,
            embedding_boost=embedding_boost_by_candidate.get(cid, 0.0),
        )
        item["hybrid_relevance_score"] = hybrid.get("hybrid_score", 0.0)
        item["hybrid_decision_prefilter"] = hybrid.get("decision", "exclude")
        item["hybrid_components"] = hybrid.get("components", {})
        item["hybrid_hits"] = hybrid.get("hits", {})
        item["hybrid_strong_signals"] = hybrid.get("strong_signals", 0)
        override = str(item.get("hybrid_decision_prefilter_override") or "").strip().lower()
        if override == "review" and item["hybrid_decision_prefilter"] == "exclude":
            item["hybrid_decision_prefilter"] = "review"
        if item["hybrid_decision_prefilter"] == "include":
            prefilter_include.append(item)
        elif item["hybrid_decision_prefilter"] == "review":
            prefilter_review.append(item)
        else:
            prefilter_exclude.append(item)
    filtered_by_prefilter = len(prefilter_exclude)

    llm_selection = run_llm_selection_queue(prefilter_review)
    llm_decisions = llm_selection.get("decisions") if isinstance(llm_selection, dict) else {}
    llm_metrics = llm_selection.get("metrics") if isinstance(llm_selection, dict) else {}
    llm_degraded = str(llm_selection.get("status", "")) in {"degraded", "disabled"}

    accepted_candidates: list[dict] = list(prefilter_include)
    for item in prefilter_review:
        decision = llm_decisions.get(item.get("candidate_id")) if isinstance(llm_decisions, dict) else None
        label = str((decision or {}).get("relevance_label") or "")
        if label == "include":
            accepted_candidates.append(item)
            continue
        if label == "exclude":
            if (
                ingress_policy.relevance_primary_never_llm_exclude_unless_explicit
                and item.get("source_role") == "primary"
                and float(item.get("hybrid_relevance_score", 0.0) or 0.0) >= HYBRID_REVIEW_THRESHOLD
            ):
                accepted_candidates.append(item)
                continue
            filtered_by_llm += 1
            continue
        if label == "needs_review":
            llm_score = float((decision or {}).get("relevance_score", 0.0) or 0.0)
            if (
                item.get("source_role") == "primary"
                or float(item.get("hybrid_relevance_score", 0.0) or 0.0) >= HYBRID_REVIEW_THRESHOLD
                or llm_score >= LLM_NEEDS_REVIEW_MIN_SCORE
            ):
                accepted_candidates.append(item)
            else:
                filtered_by_llm += 1
            continue
        degraded_min = max(HYBRID_REVIEW_THRESHOLD, ingress_policy.llm_degraded_min_hybrid, LLM_DEGRADED_MIN_HYBRID)
        if llm_degraded and float(item.get("hybrid_relevance_score", 0.0) or 0.0) >= degraded_min:
            accepted_candidates.append(item)
            continue
        filtered_by_llm += 1

    clusters: dict[str, list[dict]] = {}
    if vector_cluster_map:
        for item in accepted_candidates:
            eid = f"ev_{item['semantic_key']}"
            cid = vector_cluster_map.get(eid, item["semantic_key"])
            clusters.setdefault(cid, []).append(item)
    else:
        for item in accepted_candidates:
            clusters.setdefault(item["semantic_key"], []).append(item)

    for cluster_key, cluster_items in clusters.items():
        primary = _pick_evidence_cluster_primary(cluster_items)
        semantic_key = str(primary.get("semantic_key") or cluster_key)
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
        semantic_strength = int(primary.get("semantic_strength", 0) or 0)
        if prev_sem is not None and semantic_strength >= 2:
            try:
                prev_sem_dt = datetime.fromisoformat(str(prev_sem.get("last_seen_at")))
            except Exception:  # noqa: BLE001
                prev_sem_dt = now_dt
            if now_dt - prev_sem_dt <= timedelta(hours=DUPLICATE_WINDOW_HOURS):
                if not _cluster_has_novelty_vs_previous(primary, prev_sem):
                    semantic_duplicates += 1
                    continue

        confidence, confidence_components = compute_confidence(cluster_items, window_hours)
        cluster_domains = sorted({domain_of(it.get("source_url", "")) for it in cluster_items if it.get("source_url")})
        has_primary_source = any(it.get("source_role") == "primary" for it in cluster_items)
        has_aggregator_clickthrough = any(it.get("source_role") == "aggregator" and it.get("clickthrough_verified") for it in cluster_items)
        requires_verification = not has_primary_source and not has_aggregator_clickthrough
        if (
            ingress_policy.relevance_multi_domain_skip_verification_penalty
            and len(cluster_domains) >= 2
            and len(cluster_items) >= 2
        ):
            requires_verification = False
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
            "title_original": primary.get("title_original") or primary.get("title"),
            "title_translated": primary.get("title_for_match") or "",
            "translation_status": primary.get("translation_status") or "skipped_script",
            "body": primary.get("body") or "",
            "full_text": primary.get("full_text") or primary.get("body") or "",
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
            "hybrid_relevance_score": float(primary.get("hybrid_relevance_score", 0.0) or 0.0),
            "hybrid_components": primary.get("hybrid_components", {}),
            "hybrid_hits": primary.get("hybrid_hits", {}),
            "hybrid_prefilter_decision": primary.get("hybrid_decision_prefilter"),
            "requires_verification": requires_verification,
            "novelty": novelty,
            "significance_1_10": significance,
            "relevance_for_rf": "needs_analysis",
            "vector": {
                "enabled": bool(vector_stage.get("enabled")),
                "ok": bool(vector_stage.get("ok")),
                "embedding_model": EMBEDDING_MODEL if vector_stage.get("ok") else None,
                "cluster_id": (
                    cluster_key
                    if vector_cluster_map and str(cluster_key).startswith("cluster_")
                    else vector_cluster_map.get(event_id)
                ),
                "nearest_neighbors": neighbors_map.get(event_id, []),
                "similarity_duplicate_flag": bool(duplicate_flags.get(event_id, False)),
                "fallback_reason": vector_fallback_reason if not vector_stage.get("ok") else None,
            },
            "semantic_strength": semantic_strength,
        }
        cluster_variants = _build_cluster_variants(cluster_items, primary)
        if cluster_variants:
            event["cluster_variants"] = cluster_variants
        if event["vector"]["similarity_duplicate_flag"]:
            try:
                from x_content_quality import keep_despite_vector_duplicate_flag

                if not keep_despite_vector_duplicate_flag(primary):
                    duplicates += 1
                    continue
            except ImportError:
                duplicates += 1
                continue
        evidence_events.append(event)
        seen[fp] = {
            "last_seen_at": now_iso,
            "title": primary.get("title"),
            "source_feed": primary.get("source_feed"),
            "source_url": primary.get("source_url"),
            "published_at": primary.get("published_at"),
        }
        seen_semantic[semantic_key] = {
            "last_seen_at": now_iso,
            "title": primary.get("title"),
            "body_excerpt": str(primary.get("body") or "")[:600],
        }
        if ingress_seen_index is not None:
            try:
                from ingress_seen import record_item_seen

                record_item_seen(
                    ingress_seen_index,
                    url=primary.get("source_url"),
                    fingerprint=fp,
                    title=primary.get("title"),
                    published_at=primary.get("published_at"),
                    now_iso=now_iso,
                )
            except Exception:  # noqa: BLE001
                pass

    table = {
        "generated_at_utc": now_iso,
        "report_type": run_profile.get("report_type", "daily"),
        "window_hours": window_hours,
        "events_total": len(evidence_events),
        "duplicates_detected": duplicates,
        "semantic_duplicates_detected": semantic_duplicates,
        "filtered_irrelevant": filtered_irrelevant,
            "filtered_by_prefilter": filtered_by_prefilter,
        "filtered_by_llm": filtered_by_llm,
        "filtered_out_of_window": filtered_out_of_window,
        "fulltext_extraction": fulltext_metrics,
        "llm_selection": llm_metrics,
            "hybrid_filter": {
                "thresholds": {
                    "include": HYBRID_INCLUDE_THRESHOLD,
                    "review": HYBRID_REVIEW_THRESHOLD,
                },
                "dynamic_keywords_status": dynamic_keywords.get("status"),
                "dynamic_keywords_total": len(dynamic_keywords.get("keywords", [])),
                "prefilter_include": len(prefilter_include),
                "prefilter_review": len(prefilter_review),
                "prefilter_exclude": len(prefilter_exclude),
                "prefilter_translate": (filter_metrics or {}).get("prefilter_translate"),
            },
        "events": evidence_events[:evidence_top_k],
        "ingress_policy_profile": ingress_policy.profile,
        "evidence_top_k": evidence_top_k,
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
                "embedding_input_mode": vector_stage.get("embedding_input_mode", "unknown"),
                "embedding_input_fulltext_count": int(vector_stage.get("embedding_input_fulltext_count", 0) or 0),
                "embedding_input_fallback_count": int(vector_stage.get("embedding_input_fallback_count", 0) or 0),
                "embedding_input_fulltext_max_chars": int(vector_stage.get("embedding_input_fulltext_max_chars", 0) or 0),
                "thresholds_after_update": thresholds_after,
                "events_input": len(candidates),
                "events_after_llm_gate": len(accepted_candidates),
                "events_output": len(evidence_events),
                "fallback_to_semantic_key": not bool(vector_stage.get("ok")),
                "reason": vector_stage.get("reason") or vector_stage.get("embedding_error"),
                "embedding_error": vector_stage.get("embedding_error"),
                "embedding_batches": int(vector_stage.get("embedding_batches", 0) or 0),
                "embedding_texts_total": int(
                    vector_stage.get("embedding_texts_total", len(candidates)) or len(candidates)
                ),
                "embedding_stage_dispatch": stage_check,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    baseline_metrics = {}
    if BASELINE_METRICS_FILE.exists():
        try:
            baseline_metrics = json.loads(BASELINE_METRICS_FILE.read_text(encoding="utf-8"))
        except Exception:
            baseline_metrics = {}
    canary_started_at = (baseline_metrics.get("generated_at_utc") or now_iso)
    try:
        started_dt = parse_published_at_to_utc(canary_started_at) or now_dt
    except Exception:
        started_dt = now_dt
    canary_payload = {
        "generated_at_utc": now_iso,
        "started_at_utc": started_dt.isoformat(),
        "days_total": HYBRID_CANARY_DAYS,
        "days_elapsed": round((now_dt - started_dt).total_seconds() / 86400.0, 2),
        "active": (now_dt - started_dt) < timedelta(days=HYBRID_CANARY_DAYS),
        "baseline_events_total": int((baseline_metrics.get("evidence_metrics") or {}).get("events_total", 0) or 0),
        "hybrid_prefilter": {
            "include": len(prefilter_include),
            "review": len(prefilter_review),
            "exclude": len(prefilter_exclude),
        },
        "hybrid_output_events_total": len(evidence_events),
        "llm_review_candidates": len(prefilter_review),
    }
    HYBRID_CANARY_FILE.write_text(json.dumps(canary_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    save_event_cache({"seen_fingerprints": seen, "seen_semantic": seen_semantic, "updated_at": now_iso})
    if ingress_seen_index is not None:
        try:
            from ingress_seen import save_seen_index

            save_seen_index(ingress_seen_index)
        except Exception:  # noqa: BLE001
            pass
    table["ingress_seen"] = {
        "skipped_seen_candidates": ingress_skipped_candidates,
        "enabled": bool(ingress_seen_index is not None),
    }
    table["ingest_worker"] = (filter_metrics or {}).get("ingest_worker")
    return table


def build_evidence_table(rss_snapshot: dict, run_profile: dict) -> dict:
    """Сбор кандидатов из rss items и финализация evidence (единый путь для collect и worker)."""
    catalog = run_profile.get("catalog") if isinstance(run_profile.get("catalog"), list) else []
    policy = load_ingress_policy(run_profile)
    candidates, filter_metrics = build_candidates_from_items(
        rss_snapshot.get("items", []),
        run_profile,
        catalog=catalog,
        ingress_policy=policy,
    )
    return build_evidence_table_from_candidates(candidates, run_profile, filter_metrics=filter_metrics)


def build_evidence_table_merged(
    rss_snapshot: dict,
    run_profile: dict,
    extra_candidates: list[dict],
    *,
    worker_filter_metrics: dict | None = None,
) -> dict:
    """Collect + ingest_worker: объединённые кандидаты → один vector/LLM/evidence прогон."""
    from ingest_worker import merge_candidates_dedup

    catalog = run_profile.get("catalog") if isinstance(run_profile.get("catalog"), list) else []
    policy = load_ingress_policy(run_profile)
    collect_candidates, collect_fm = build_candidates_from_items(
        rss_snapshot.get("items", []),
        run_profile,
        catalog=catalog,
        ingress_policy=policy,
    )
    merged = merge_candidates_dedup(collect_candidates, extra_candidates)
    filter_metrics = dict(collect_fm)
    if worker_filter_metrics:
        for key in ("filtered_irrelevant", "filtered_out_of_window"):
            filter_metrics[key] = int(filter_metrics.get(key, 0) or 0) + int(worker_filter_metrics.get(key, 0) or 0)
        filter_metrics["ingest_worker"] = {
            "candidates_from_queue": len(extra_candidates),
            "candidates_merged_total": len(merged),
            **{k: worker_filter_metrics.get(k) for k in ("batches", "claimed_total", "dedup_skipped") if k in worker_filter_metrics},
        }
    return build_evidence_table_from_candidates(merged, run_profile, filter_metrics=filter_metrics)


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


def build_anti_hallucination_guard(
    snapshots: dict,
    evidence_table: dict,
    vector_metrics: dict | None = None,
) -> dict:
    partial_or_error = []
    for key in ("rss", "newsnow", "websites", "social_browser"):
        snap = snapshots.get(key) or {}
        status = snap.get("status")
        if status in {"partial", "error", "missing"}:
            partial_or_error.append({"source": key, "status": status})
        elif key == "social_browser" and int(snap.get("failed", 0) or 0) > 0:
            partial_or_error.append({"source": key, "status": "partial", "failed": snap.get("failed")})
    out = {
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
    vm = vector_metrics or {}
    texts_total = int(vm.get("embedding_texts_total", 0) or 0)
    fallback_count = int(vm.get("embedding_input_fallback_count", 0) or 0)
    if texts_total > 0:
        ratio = fallback_count / texts_total
        out["embedding_fulltext_ratio"] = round(1.0 - ratio, 3)
        if ratio > EMBEDDING_FALLBACK_WARN_RATIO:
            out.setdefault("warnings", []).append(
                "vector_embedding_high_title_feed_fallback_ratio:"
                f"{round(ratio, 3)}>{EMBEDDING_FALLBACK_WARN_RATIO}"
            )
    if not vm.get("ok", True):
        out.setdefault("warnings", []).append(
            f"vector_stage_fallback:{vm.get('reason') or vm.get('embedding_error') or 'unknown'}"
        )
    return out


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
    try:
        return _classify_subject_group(title, source_feed)
    except NameError:
        text = f"{title} {source_feed}".lower()
        for group, markers in SUBJECT_GROUPS.items():
            for marker in markers:
                if marker in text:
                    return group, marker
        return "neutral", "unspecified"


def infer_stance_type(title: str, subject_group: str) -> str:
    try:
        return _infer_stance_type(title, subject_group)
    except NameError:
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
    try:
        from digest_prose_sanitizer import extract_article_html_segment, sanitize_prose  # noqa: WPS433
        from urllib.parse import urlparse

        segment = extract_article_html_segment(text)
        plain = html_to_text(segment)
        host = urlparse(url).netloc or ""
        plain = sanitize_prose(plain, url_host=host, source_url=url)
    except ImportError:
        plain = html_to_text(text)
    return plain[:6000]


def build_thesis_from_article_text(
    article_text: str,
    fallback_title: str,
    *,
    source_url: str = "",
) -> str:
    text = normalize_text(article_text)
    title = normalize_text(fallback_title)
    if not text:
        return title
    try:
        from digest_prose_sanitizer import strip_fulltext_feed_chrome  # noqa: WPS433

        text = strip_fulltext_feed_chrome(text, source_url=source_url)
    except ImportError:
        pass
    if not text:
        return title

    sentences = THESIS_SENTENCE_SPLIT_RE.split(text)
    picked: list[str] = []
    for sentence in sentences:
        clean = normalize_text(sentence)
        if len(clean) < 60:
            continue
        low = clean.lower()
        if any(marker in low for marker in THESIS_NOISE_MARKERS):
            continue
        picked.append(clean)
        if len(" ".join(picked)) >= 260 or len(picked) >= 2:
            break

    if picked:
        thesis = normalize_text(" ".join(picked))[:320]
        return thesis

    if len(text) >= 80:
        return normalize_text(text[:280])
    return title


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


def _summarize_rss_failure_errors(rss: dict) -> str:
    """Агрегирует коды ошибок RSS для editorial_notes (без фиксированного «503, тайм-аут»)."""
    rss_failed = int(rss.get("feeds_failed", 0) or 0)
    rss_total = int(rss.get("feeds_total", 0) or 0)
    if rss_failed <= 0:
        return ""
    buckets: dict[str, int] = {}
    for row in rss.get("errors") or []:
        if not isinstance(row, dict):
            continue
        err = normalize_text(row.get("error") or "").lower()
        if "http_error:404" in err or "404" in err:
            key = "404"
        elif "503" in err:
            key = "503"
        elif "502" in err:
            key = "502"
        elif "504" in err:
            key = "504"
        elif "timeout" in err or "timed out" in err:
            key = "timeout"
        elif "parse_error" in err or "empty_feed" in err:
            key = "parse/empty"
        else:
            key = "other"
        buckets[key] = buckets.get(key, 0) + 1
    rss_failures_path = RUNTIME_DIR / "rss_feed_failures_latest.json"
    if not buckets and rss_failures_path.exists():
        try:
            payload = json.loads(rss_failures_path.read_text(encoding="utf-8"))
            for row in payload.get("errors") or []:
                if not isinstance(row, dict):
                    continue
                err = normalize_text(row.get("error") or "").lower()
                if "http_error:404" in err:
                    key = "404"
                elif "503" in err:
                    key = "503"
                elif "timeout" in err or "timed out" in err:
                    key = "timeout"
                elif "parse_error" in err or "empty_feed" in err:
                    key = "parse/empty"
                else:
                    key = "other"
                buckets[key] = buckets.get(key, 0) + 1
        except Exception:  # noqa: BLE001
            pass
    if not buckets:
        return f"RSS: {rss_failed}/{rss_total} каналов недоступны."
    parts = [f"{k}: {v}" for k, v in sorted(buckets.items())]
    return f"RSS: {rss_failed}/{rss_total} недоступны ({', '.join(parts)})."


def _summarize_telegram_partial_channels(telegram: dict) -> str:
    """Детализирует partial-каналы Telegram для editorial_notes."""
    detail = _telegram_availability_detail(telegram)
    partial_ids: list[str] = []
    report_path = RUNTIME_DIR / "telegram_collect_report_latest.json"
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            for row in report.get("per_channel") or []:
                if not isinstance(row, dict):
                    continue
                if row.get("status") != "partial":
                    continue
                sid = str(row.get("source_id") or row.get("telegram_handle") or "").strip()
                if sid:
                    partial_ids.append(sid)
        except Exception:  # noqa: BLE001
            pass
    if partial_ids:
        shown = ", ".join(partial_ids[:12])
        if len(partial_ids) > 12:
            shown += f" (+{len(partial_ids) - 12})"
        return f"{detail} Partial-каналы: {shown}."
    return detail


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
    rss_failure_note = _summarize_rss_failure_errors(rss)
    if rss_failure_note:
        fixed_note_parts.append(rss_failure_note)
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
    if telegram.get("status") != "ok" or telegram.get("budget_exhausted"):
        fixed_note_parts.append(_summarize_telegram_partial_channels(telegram))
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
    for item in (source_snapshots.get("social_browser", {}) or {}).get("per_source", []):
        if item.get("source_id"):
            traces[item.get("source_id")] = item
        if item.get("url"):
            traces[item.get("url")] = item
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
    for soc in (sources.get("social_browser", {}) or {}).get("urls", []) or []:
        if not isinstance(soc, dict):
            continue
        configured_rows.append(
            {
                "coverage_id": f"x::{soc.get('id')}",
                "source_id": soc.get("id"),
                "name": soc.get("name"),
                "url": soc.get("url"),
                "telegram_handle": "",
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
        content_gap = (
            attempted
            and status in {"ok", "partial"}
            and evidence_count == 0
            and not in_digest
        )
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
                "content_gap": content_gap,
            }
        )
        if not attempted:
            missing.append(sid)
    content_gaps = [r["source_id"] for r in rows if r.get("content_gap")]
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "coverage_total": len(rows),
        "attempted_total": attempted_count,
        "attempted_ratio": round((attempted_count / len(rows)), 4) if rows else 0.0,
        "missing_runtime_traces": missing,
        "critical_missing_sources": missing,
        "content_gap_sources": content_gaps,
        "content_gap_count": len(content_gaps),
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
            "thesis": build_thesis_from_article_text(
                article_text,
                event.get("title", ""),
                source_url=str(event.get("source_url") or ""),
            ),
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
    try:
        from digest_assessment_rules import polish_assessments_payload  # noqa: WPS433

        payload = polish_assessments_payload(payload)
    except ImportError:
        pass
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
    evidence = payload.get("evidence_table", {}) if isinstance(payload, dict) else {}
    llm_selection = ((evidence.get("llm_selection") if isinstance(evidence, dict) else {}) or {})
    hybrid_filter = ((evidence.get("hybrid_filter") if isinstance(evidence, dict) else {}) or {})

    degraded = (
        availability.get("unavailable")
        or rss.get("status") != "ok"
        or newsnow.get("status") != "ok"
        or str(llm_selection.get("status", "")) == "degraded"
    )
    if not degraded:
        return

    rss_ingress = (rss.get("ingress_seen_metrics") or {}) if isinstance(rss, dict) else {}
    evidence_ingress = (evidence.get("ingress_seen") or {}) if isinstance(evidence, dict) else {}
    websites_ms = int(websites.get("stage_elapsed_ms") or 0)
    llm_errors = int(llm_selection.get("llm_errors", 0) or 0)
    runbook_alerts: list[str] = []
    if websites_ms > 400_000 and llm_errors > 50:
        runbook_alerts.append("degraded_runbook:websites_slow_and_llm_errors")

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
        "llm_selection_status": llm_selection.get("status"),
        "llm_retry_exhausted": bool(llm_selection.get("fallback_used")),
        "llm_errors": llm_errors,
        "ingress_seen": {
            "enabled": bool(rss_ingress.get("enabled") or evidence_ingress.get("enabled")),
            "skipped_seen_items": int(rss_ingress.get("skipped_seen_items") or 0),
            "skipped_seen_candidates": int(evidence_ingress.get("skipped_seen_candidates") or 0),
        },
        "website_page_cache_hits": int(websites.get("website_page_cache_hits") or 0),
        "runbook_alerts": runbook_alerts,
        "hybrid_prefilter": {
            "include": hybrid_filter.get("prefilter_include"),
            "review": hybrid_filter.get("prefilter_review"),
            "exclude": hybrid_filter.get("prefilter_exclude"),
        },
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
    social = source_snapshots.get("social_browser", {})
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
        (
            f"- X/social_browser: checked={social.get('checked', 0)} failed={social.get('failed', 0)} "
            f"status={social.get('status')} session={social.get('session_available')}"
        ),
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
    ing = (source_snapshots.get("rss") or {}).get("ingress_cap_metrics") or {}
    pr = (source_snapshots.get("rss") or {}).get("priority_retry") or {}
    gap = source_snapshots.get("catalog_gap") or {}
    lines.extend(
        [
            "",
            "## Ingress drops",
            f"- max_merged_items_total: {ing.get('max_merged_items_total', 'n/a')}",
            f"- items_after_per_source_cap: {ing.get('items_after_per_source_cap', 0)}",
            f"- dropped_by_per_source_cap: {ing.get('dropped_by_per_source_cap', 0)}",
            f"- dropped_by_global_cap: {ing.get('dropped_by_global_cap', 0)}",
            f"- sources_represented: {ing.get('sources_represented', 0)}",
            f"- priority_retry attempted: {pr.get('attempted', 0)} recovered_items: {pr.get('recovered_items', 0)}",
            f"- catalog_gap items: {len(gap.get('items') or [])} content_gaps in coverage: "
            f"{source_coverage.get('content_gap_count', 0)}",
        ]
    )
    ACCEPTANCE_REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    utc_now = datetime.now(timezone.utc).isoformat()
    run_start = perf_counter()
    ingest_drain_metrics: dict = {}
    try:
        from ingest_queue import drain_pending_batch, ingest_queue_enabled, queue_stats

        if ingest_queue_enabled():
            ingest_drain_metrics = drain_pending_batch()
            ingest_drain_metrics["queue_stats_before"] = queue_stats()
    except Exception as exc:  # noqa: BLE001
        ingest_drain_metrics = {"enabled": False, "error": str(exc)}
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
            "sources_file": str(get_sources_file()),
            "catalog_size": 0,
        }
        SOURCE_COVERAGE_FILE.write_text(
            json.dumps(failure_payload, ensure_ascii=False, indent=2, default=_json_default),
            encoding="utf-8",
        )
        print(json.dumps(failure_payload, ensure_ascii=False, indent=2, default=_json_default))
        raise SystemExit(2)
    source_queue = build_source_queue(source_inventory)
    ingress_policy = load_ingress_policy(run_profile)
    run_profile["catalog"] = source_catalog if isinstance(source_catalog, list) else []
    feed_class_map: dict[str, str] = {}
    for entry in source_inventory.get("catalog") or []:
        if isinstance(entry, dict) and entry.get("id"):
            feed_class_map[str(entry["id"])] = str(entry.get("source_class") or entry.get("class") or "C3").upper()

    social_urls = (sources.get("social_browser", {}) or {}).get("urls", [])
    rss_snapshot = collect_rss_snapshot(
        rss_feeds if isinstance(rss_feeds, list) else [],
        STAGE_BUDGETS_SEC["rss"],
        feed_class_map=feed_class_map,
        items_per_feed_by_class=ingress_policy.items_per_feed_by_class,
    )
    websites_snapshot = probe_websites(websites if isinstance(websites, list) else [], STAGE_BUDGETS_SEC["websites"])
    telegram_snapshot = collect_telegram_snapshot(tg_channels, STAGE_BUDGETS_SEC["telegram"])
    try:
        from ingest_queue import enqueue_snapshot, ingest_queue_enabled, queue_stats

        if ingest_queue_enabled():
            enqueue_snapshot("rss", rss_snapshot)
            enqueue_snapshot("websites", websites_snapshot)
            enqueue_snapshot("telegram", telegram_snapshot)
            ingest_drain_metrics["queue_stats_after"] = queue_stats()
    except Exception as exc:  # noqa: BLE001
        ingest_drain_metrics.setdefault("enqueue_error", str(exc))
    social_snapshot = collect_social_browser_snapshot(
        social_urls if isinstance(social_urls, list) else [],
        STAGE_BUDGETS_SEC["social_browser"],
    )
    rss_snapshot["items"] = merge_rss_and_telegram_news_items(
        rss_snapshot.get("items", []),
        telegram_snapshot.get("items", []),
    )
    rss_snapshot["items"] = merge_rss_and_telegram_news_items(
        rss_snapshot.get("items", []),
        websites_snapshot.get("items", []),
    )
    rss_snapshot["items"] = merge_rss_and_telegram_news_items(
        rss_snapshot.get("items", []),
        social_snapshot.get("items", []),
    )
    priority_retry_metrics: dict = {"enabled": False}
    if ingress_policy.priority_retry_enabled:
        retry_targets = collect_retry_targets(
            source_inventory=source_inventory,
            source_queue=source_queue,
            rss_snapshot=rss_snapshot,
            websites_snapshot=websites_snapshot,
            telegram_snapshot=telegram_snapshot,
            policy=ingress_policy,
        )
        if retry_targets:
            priority_retry_metrics = run_priority_retry_pass(
                sys.modules[__name__],
                targets=retry_targets,
                policy=ingress_policy,
                rss_feeds=rss_feeds if isinstance(rss_feeds, list) else [],
                websites=websites if isinstance(websites, list) else [],
                tg_channels=tg_channels,
            )
            if priority_retry_metrics.get("items"):
                rss_snapshot["items"] = merge_rss_and_telegram_news_items(
                    rss_snapshot.get("items", []),
                    priority_retry_metrics.get("items", []),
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
    for item in social_snapshot.get("per_source", []):
        if item.get("source_id"):
            existing_trace_keys[item.get("source_id")] = True
        if item.get("url"):
            existing_trace_keys[item.get("url")] = True
    if ingress_policy.catalog_gap_collect_content:
        catalog_gap_snapshot = collect_catalog_gap_content(
            sys.modules[__name__],
            catalog=source_inventory.get("catalog", []),
            existing_traces=existing_trace_keys,
            policy=ingress_policy,
        )
    else:
        catalog_gap_snapshot = collect_catalog_gap_snapshot(
            source_inventory.get("catalog", []),
            existing_trace_keys,
            max(STAGE_BUDGETS_SEC["fallback"], 60.0),
        )
    if catalog_gap_snapshot.get("items"):
        rss_snapshot["items"] = merge_rss_and_telegram_news_items(
            rss_snapshot.get("items", []),
            catalog_gap_snapshot.get("items", []),
        )
    browser_fallback_snapshot = run_browser_fallback_for_sites(websites_snapshot, STAGE_BUDGETS_SEC["fallback"])
    if browser_fallback_snapshot.get("items"):
        rss_snapshot["items"] = merge_rss_and_telegram_news_items(
            rss_snapshot.get("items", []),
            browser_fallback_snapshot.get("items", []),
        )
    newsnow_snapshot = run_newsnow_collector(timeout_sec=int(STAGE_BUDGETS_SEC["newsnow"]))
    fallback_snapshot = collect_newsnow_fallback(newsnow_snapshot, STAGE_BUDGETS_SEC["fallback"])
    merged_items, ingress_cap_metrics = apply_ingress_cap_to_merged_items(
        rss_snapshot.get("items", []),
        catalog=source_inventory.get("catalog", []),
        source_queue=source_queue,
        ingress_policy=ingress_policy,
    )
    rss_snapshot["items"] = merged_items
    rss_snapshot["ingress_cap_metrics"] = ingress_cap_metrics
    rss_snapshot["priority_retry"] = priority_retry_metrics
    try:
        from ingress_seen import filter_items_by_seen, load_seen_index, skip_seen_enabled

        seen_index = load_seen_index()
        filtered_items, ingress_skipped_seen = filter_items_by_seen(merged_items, index=seen_index)
        rss_snapshot["items"] = filtered_items
        rss_snapshot["ingress_seen_metrics"] = {
            "enabled": skip_seen_enabled(),
            "skipped_seen_items": ingress_skipped_seen,
        }
    except Exception as exc:  # noqa: BLE001
        rss_snapshot["ingress_seen_metrics"] = {"enabled": False, "error": str(exc)}
    worker_candidates: list[dict] = []
    worker_filter_metrics: dict = {}
    try:
        from ingest_worker import ingest_worker_enabled, run_ingest_worker_pass, summarize_worker_result

        if ingest_worker_enabled():
            worker_result = run_ingest_worker_pass(run_profile)
            ingest_drain_metrics.update(summarize_worker_result(worker_result))
            worker_candidates = worker_result.get("candidates") or []
            worker_filter_metrics = worker_result.get("filter_metrics") or {}
            ingest_drain_metrics["queue_stats_after_worker"] = worker_result.get("pending_left")
    except Exception as exc:  # noqa: BLE001
        ingest_drain_metrics["worker_error"] = str(exc)
    if worker_candidates:
        evidence_table = build_evidence_table_merged(
            rss_snapshot,
            run_profile,
            worker_candidates,
            worker_filter_metrics=worker_filter_metrics,
        )
    else:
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
        "social_browser": social_snapshot,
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
        "dynamic_keywords": {
            "path": str(DYNAMIC_KEYWORDS_FILE),
            "status": evidence_table.get("hybrid_filter", {}).get("dynamic_keywords_status"),
            "keywords_total": evidence_table.get("hybrid_filter", {}).get("dynamic_keywords_total", 0),
        },
        "availability_note": access_note,
    }
    vector_metrics_summary: dict = {"enabled": ENABLE_EMBEDDING, "embedding_model": EMBEDDING_MODEL}
    if VECTOR_METRICS_FILE.exists():
        try:
            vector_metrics_summary = json.loads(VECTOR_METRICS_FILE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    anti_hallucination_guard = build_anti_hallucination_guard(
        source_snapshots,
        evidence_table,
        vector_metrics_summary,
    )
    output_quality_linter = build_output_quality_linter(evidence_table)
    news_assessments_payload = build_news_assessments(evidence_table, source_snapshots)
    quality_gates = run_quality_gates(news_assessments_payload)
    source_coverage = build_source_coverage_report(source_inventory, source_snapshots, evidence_table, sources)

    payload = {
        "ingest_queue": ingest_drain_metrics,
        "run_context": {
            "generated_at_utc": utc_now,
            "target_reports": ["05:30", "17:30"],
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
        "sources_file": str(get_sources_file()),
        "source_catalog_size": len(source_catalog) if isinstance(source_catalog, list) else 0,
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
            "filtered_by_prefilter": evidence_table.get("filtered_by_prefilter", 0),
            "filtered_by_llm": evidence_table.get("filtered_by_llm", 0),
            "llm_selection": evidence_table.get("llm_selection", {}),
            "hybrid_filter": evidence_table.get("hybrid_filter", {}),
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
            "enabled": bool(vector_metrics_summary.get("enabled", ENABLE_EMBEDDING)),
            "embedding_model": vector_metrics_summary.get("embedding_model", EMBEDDING_MODEL),
            "ok": vector_metrics_summary.get("ok"),
            "reason": vector_metrics_summary.get("reason") or vector_metrics_summary.get("embedding_error"),
            "fallback_to_semantic_key": vector_metrics_summary.get("fallback_to_semantic_key"),
            "embedding_batches": vector_metrics_summary.get("embedding_batches"),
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
            "If vector_metrics.ok is false, note vector clustering fallback (semantic_key) in EDITORIAL_NOTES; do not claim embedding_model is unavailable unless reason confirms it.",
        ],
    }
    write_degradation_postmortem(payload)
    write_acceptance_report(source_snapshots, source_inventory, source_queue, gpu_metrics, source_coverage)
    cron_summary = build_cron_stdout_summary(sanitize_for_json(payload))
    stdout_json = json.dumps(cron_summary, ensure_ascii=False, indent=2, default=_json_default)
    print(_sanitize_json_stdout(stdout_json))


def _sanitize_json_stdout(text: str) -> str:
    """Убирает zero-width символы из stdout cron prerun (Telegram ZWSP и т.п.)."""
    hermes_agent = Path("/home/maksim/.hermes/hermes-agent")
    agent_root = str(hermes_agent)
    if agent_root not in sys.path:
        sys.path.insert(0, agent_root)
    try:
        from tools.cronjob_tools import strip_cron_invisible_chars

        return strip_cron_invisible_chars(text)
    except Exception:  # noqa: BLE001
        for char in ("\u200b", "\u200c", "\u200d", "\ufeff", "\u2060"):
            text = text.replace(char, "")
        return text


if __name__ == "__main__":
    main()
