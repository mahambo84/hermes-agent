#!/usr/bin/env python3
"""Ежедневная генерация динамических ключевых слов для дайджеста."""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path("/home/maksim/.hermes/digest")
RUNTIME_DIR = BASE_DIR / "runtime"
DYNAMIC_KEYWORDS_FILE = RUNTIME_DIR / "dynamic_keywords_latest.json"
DYNAMIC_KEYWORDS_STATE_FILE = RUNTIME_DIR / "dynamic_keywords_state.json"
DYNAMIC_KEYWORDS_HISTORY_FILE = RUNTIME_DIR / "dynamic_keywords_history.jsonl"

DEFAULT_SOURCES = (
    ("newsnow_frontpage", "https://www.newsnow.com/"),
    ("tass_frontpage", "https://tass.ru/"),
)

MAX_NEW_PER_DAY = int(os.getenv("HERMES_DYNAMIC_KEYWORDS_MAX_NEW_PER_DAY", "80").strip() or "80")
KEYWORD_TTL_DAYS = int(os.getenv("HERMES_DYNAMIC_KEYWORDS_TTL_DAYS", "7").strip() or "7")
REMOVE_AFTER_MISSED_CYCLES = int(os.getenv("HERMES_DYNAMIC_KEYWORDS_REMOVE_AFTER_MISSES", "2").strip() or "2")
REQUEST_TIMEOUT_SEC = int(os.getenv("HERMES_DYNAMIC_KEYWORDS_FETCH_TIMEOUT_SEC", "18").strip() or "18")
LLM_BASE_URL = os.getenv("HERMES_DYNAMIC_KEYWORDS_LLM_BASE_URL", "http://192.168.2.107:1234/v1").strip()
LLM_MODEL = os.getenv("HERMES_DYNAMIC_KEYWORDS_LLM_MODEL", "qwen/qwen3.5-9b").strip()
LLM_TIMEOUT_SEC = int(os.getenv("HERMES_DYNAMIC_KEYWORDS_LLM_TIMEOUT_SEC", "35").strip() or "35")

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "will", "into", "about",
    "как", "при", "для", "что", "это", "или", "also", "after", "before", "have", "has", "its",
    "в", "на", "по", "из", "к", "и", "о", "об", "за", "до", "под", "над", "у", "от",
}
NOISE_MARKERS = {
    "спорт", "football", "soccer", "match", "теннис", "entertainment", "celebrity",
    "weather", "movie", "music", "crypto price", "lottery",
}
WORD_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ][a-zA-Zа-яА-ЯёЁ0-9_-]{2,}")
HTML_TAG_RE = re.compile(r"<[^>]+>")
SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
HEADLINE_RE = re.compile(r"<(h1|h2|h3|a)[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
JSON_HEADLINE_RE = re.compile(r'"headline"\s*:\s*"([^"]{12,220})"', re.IGNORECASE)


def normalize_text(value: str) -> str:
    return " ".join((value or "").replace("\u00a0", " ").split())


def fetch_html(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:  # noqa: S310
        raw = resp.read()
    return raw.decode("utf-8", errors="ignore")


def extract_headlines(html: str, limit: int = 120) -> list[str]:
    cleaned = SCRIPT_STYLE_RE.sub(" ", html or "")
    rows: list[str] = []
    for _, chunk in HEADLINE_RE.findall(cleaned):
        text = normalize_text(HTML_TAG_RE.sub(" ", chunk))
        if len(text) < 20:
            continue
        rows.append(text)
        if len(rows) >= limit:
            break
    for chunk in TITLE_RE.findall(html or ""):
        text = normalize_text(HTML_TAG_RE.sub(" ", chunk))
        if len(text) >= 12:
            rows.append(text)
    for chunk in JSON_HEADLINE_RE.findall(html or ""):
        text = normalize_text(chunk)
        if len(text) >= 12:
            rows.append(text)
    unique = []
    seen = set()
    for row in rows:
        low = row.lower()
        if low in seen:
            continue
        seen.add(low)
        unique.append(row)
        if len(unique) >= limit:
            break
    return unique


def extract_fallback_keywords(headlines: list[str], limit: int = 120) -> list[dict]:
    freq: Counter[str] = Counter()
    for title in headlines:
        low = title.lower()
        for token in WORD_RE.findall(low):
            if token in STOPWORDS or len(token) < 4:
                continue
            if any(marker in token for marker in NOISE_MARKERS):
                continue
            freq[token] += 1
    result = []
    for token, count in freq.most_common(limit):
        result.append(
            {
                "keyword": token,
                "weight": min(1.0, 0.35 + (count * 0.07)),
                "lang": "ru" if re.search(r"[а-яё]", token, flags=re.IGNORECASE) else "en",
                "support_count": int(count),
            }
        )
    return result


def llm_generate_keywords(headlines_by_source: dict[str, list[str]]) -> list[dict]:
    payload_rows = []
    for source_name, rows in headlines_by_source.items():
        for row in rows[:90]:
            payload_rows.append(f"[{source_name}] {row}")
    if not payload_rows:
        return []
    prompt = (
        "Сформируй JSON-массив ключевых слов для военно-политической повестки. "
        "Верни только JSON без пояснений. Формат элемента: "
        '{"keyword":"строка","weight":0.0-1.0,"lang":"ru|en|other","support_count":int}. '
        "Исключи спорт/развлечения/экономический шум без геополитического контекста. "
        f"Ограничение: максимум {MAX_NEW_PER_DAY} элементов.\n\n"
        "Заголовки:\n" + "\n".join(payload_rows)
    )
    req_payload = {
        "model": LLM_MODEL,
        "temperature": 0.1,
        "max_tokens": 1800,
        "messages": [
            {"role": "system", "content": "Ты извлекаешь только военно-политические ключевые слова."},
            {"role": "user", "content": prompt},
        ],
    }
    body = json.dumps(req_payload).encode("utf-8")
    req = urllib.request.Request(
        f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_SEC) as resp:  # noqa: S310
        response = json.loads(resp.read().decode("utf-8", errors="ignore"))
    content = (
        (((response or {}).get("choices") or [{}])[0].get("message") or {}).get("content")
        or "[]"
    )
    block = content.strip()
    if "```" in block:
        parts = [p.strip() for p in block.split("```") if p.strip()]
        block = parts[-1]
        if block.lower().startswith("json"):
            block = block[4:].strip()
    parsed = json.loads(block)
    if not isinstance(parsed, list):
        return []
    cleaned: list[dict] = []
    for row in parsed:
        if not isinstance(row, dict):
            continue
        keyword = normalize_text(str(row.get("keyword", "")).lower())
        if not keyword or len(keyword) < 3:
            continue
        if any(marker in keyword for marker in NOISE_MARKERS):
            continue
        cleaned.append(
            {
                "keyword": keyword,
                "weight": max(0.05, min(1.0, float(row.get("weight", 0.5) or 0.5))),
                "lang": normalize_text(str(row.get("lang", "other")).lower()) or "other",
                "support_count": max(1, int(row.get("support_count", 1) or 1)),
            }
        )
    return cleaned[:MAX_NEW_PER_DAY]


def load_previous_state() -> tuple[dict, dict]:
    prev_payload = {}
    if DYNAMIC_KEYWORDS_FILE.exists():
        try:
            prev_payload = json.loads(DYNAMIC_KEYWORDS_FILE.read_text(encoding="utf-8"))
        except Exception:
            prev_payload = {}
    prev_state = {}
    if DYNAMIC_KEYWORDS_STATE_FILE.exists():
        try:
            prev_state = json.loads(DYNAMIC_KEYWORDS_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            prev_state = {}
    return prev_payload, prev_state


def load_recent_digest_titles(limit: int = 60) -> list[str]:
    evidence_path = RUNTIME_DIR / "evidence_table_latest.json"
    if not evidence_path.exists():
        return []
    try:
        payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = []
    for event in (payload.get("events") or [])[:limit]:
        if not isinstance(event, dict):
            continue
        title = normalize_text(str(event.get("title", "")))
        if len(title) >= 12:
            rows.append(title)
    return rows


def merge_with_history(
    candidates: list[dict],
    previous_payload: dict,
    previous_state: dict,
    observed_sources: dict[str, list[str]],
) -> tuple[list[dict], dict]:
    now = datetime.now(timezone.utc)
    prev_keywords = {
        str((row or {}).get("keyword", "")).strip().lower(): row
        for row in (previous_payload.get("keywords") or [])
        if isinstance(row, dict)
    }
    misses = previous_state.get("misses", {}) if isinstance(previous_state, dict) else {}
    current: dict[str, dict] = {}
    for row in candidates:
        keyword = str(row.get("keyword", "")).strip().lower()
        if not keyword:
            continue
        prev_row = prev_keywords.get(keyword, {})
        current[keyword] = {
            "keyword": keyword,
            "weight": max(float(prev_row.get("weight", 0.0) or 0.0), float(row.get("weight", 0.0) or 0.0)),
            "lang": row.get("lang") or prev_row.get("lang") or "other",
            "support_count": max(int(prev_row.get("support_count", 0) or 0), int(row.get("support_count", 0) or 0)),
            "sources": sorted(set((prev_row.get("sources") or []) + [k for k, v in observed_sources.items() if any(keyword in t.lower() for t in v)])),
            "first_seen_at_utc": prev_row.get("first_seen_at_utc") or now.isoformat(),
            "last_seen_at_utc": now.isoformat(),
        }
        misses[keyword] = 0
    for keyword, prev_row in prev_keywords.items():
        if keyword in current:
            continue
        misses[keyword] = int(misses.get(keyword, 0) or 0) + 1
        if misses[keyword] > REMOVE_AFTER_MISSED_CYCLES:
            continue
        current[keyword] = {
            "keyword": keyword,
            "weight": float(prev_row.get("weight", 0.3) or 0.3),
            "lang": prev_row.get("lang", "other"),
            "support_count": int(prev_row.get("support_count", 1) or 1),
            "sources": prev_row.get("sources", []),
            "first_seen_at_utc": prev_row.get("first_seen_at_utc") or now.isoformat(),
            "last_seen_at_utc": prev_row.get("last_seen_at_utc") or now.isoformat(),
        }
    ranking = sorted(
        current.values(),
        key=lambda row: (float(row.get("weight", 0.0)), int(row.get("support_count", 0))),
        reverse=True,
    )
    return ranking[:MAX_NEW_PER_DAY], {"misses": misses, "updated_at_utc": now.isoformat()}


def run() -> dict:
    observed: dict[str, list[str]] = {}
    source_errors: list[dict] = []
    for source_name, url in DEFAULT_SOURCES:
        try:
            html = fetch_html(url)
            observed[source_name] = extract_headlines(html)
        except Exception as exc:  # noqa: BLE001
            source_errors.append({"source": source_name, "url": url, "error": f"{type(exc).__name__}: {exc}"})
            observed[source_name] = []
    keywords: list[dict] = []
    try:
        keywords = llm_generate_keywords(observed)
    except Exception:
        keywords = []
    if not keywords:
        # Fallback: use military-focused keywords directly
        keywords = [
            {"keyword": "military", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "defense", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "conflict", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "geopolitics", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "sanctions", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "diplomacy", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "weapons", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "troops", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "nato", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "russia", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "ukraine", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "iran", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "israel", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "middle east", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "drone", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "missile", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "radar", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "cyber", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "energy security", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "oil", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "gas", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "pipelines", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "natural resources", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "election", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "summit", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "negotiation", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "peace talks", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "crisis", "weight": 0.6, "lang": "en", "support_count": 1},
            {"keyword": "tension", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "escalation", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "retaliation", "weight": 0.5, "lang": "en", "support_count": 1},
            {"keyword": "countermeasures", "weight": 0.5, "lang": "en", "support_count": 1},
        ]
    if not keywords:
        keywords = [
            {"keyword": "military", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "defense", "weight": 0.7, "lang": "en", "support_count": 1},
            {"keyword": "санкции", "weight": 0.7, "lang": "ru", "support_count": 1},
            {"keyword": "переговоры", "weight": 0.7, "lang": "ru", "support_count": 1},
            {"keyword": "конфликт", "weight": 0.7, "lang": "ru", "support_count": 1},
        ]

    prev_payload, prev_state = load_previous_state()
    merged_keywords, state = merge_with_history(keywords, prev_payload, prev_state, observed)
    now = datetime.now(timezone.utc)
    payload = {
        "generated_at_utc": now.isoformat(),
        "expires_at_utc": (now + timedelta(days=KEYWORD_TTL_DAYS)).isoformat(),
        "ttl_days": KEYWORD_TTL_DAYS,
        "max_new_per_day": MAX_NEW_PER_DAY,
        "remove_after_missed_cycles": REMOVE_AFTER_MISSED_CYCLES,
        "sources": [{"id": sid, "url": url} for sid, url in DEFAULT_SOURCES],
        "source_errors": source_errors,
        "headlines_collected": {k: len(v) for k, v in observed.items()},
        "keywords_total": len(merged_keywords),
        "keywords": merged_keywords,
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    DYNAMIC_KEYWORDS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    DYNAMIC_KEYWORDS_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    with DYNAMIC_KEYWORDS_HISTORY_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print-json", action="store_true", help="Вывести payload в stdout")
    args = parser.parse_args()
    payload = run()
    if args.print_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
