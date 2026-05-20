#!/usr/bin/env python3
"""Качество текста X/Twitter: JS-wall, DOM-мусор, подготовка для hybrid/embedding."""

from __future__ import annotations

import re

_X_PAGE_BLOCKED_MARKERS = (
    "javascript is not available",
    "we've detected that javascript",
    "enable javascript in your browser",
    "something went wrong",
    "privacy related extensions",
)

_X_DOM_NOISE_RE = re.compile(
    r"(?:<[^>]+>|css-[a-z0-9_-]+|r-[a-z0-9_-]+|path\s+d=|M\d+[\d.,]+l[\d.,]+|@(?:layer|container))",
    re.IGNORECASE,
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_SCRIPT_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_HTML_STYLE_RE = re.compile(r"<style[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)

_TWEET_TEXT_BLOCK_RE = re.compile(
    r'data-testid=["\']tweetText["\'][^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)


def normalize_text(value: str) -> str:
    return " ".join(str(value or "").split())


def x_status_id_from_url(url: str) -> str | None:
    m = re.search(r"/status/(\d+)", normalize_text(url), re.IGNORECASE)
    return m.group(1) if m else None


_X_STATUS_HREF_RE = re.compile(
    r"(?:https?://(?:x|twitter)\.com/[^/\s\"']+/status/\d+|/[^/\s\"']+/status/\d+)",
    re.IGNORECASE,
)


def html_has_x_status_links(html: str) -> bool:
    """В HTML есть ссылки на посты — частичный рендер ленты при noscript-баннере."""
    return bool(_X_STATUS_HREF_RE.search(html or ""))


def is_x_page_blocked_text(text: str) -> bool:
    """Маркеры JS-wall в тексте (noscript, html_to_text)."""
    lc = normalize_text(text).lower()
    return any(marker in lc for marker in _X_PAGE_BLOCKED_MARKERS)


def is_x_page_blocked_html(html: str) -> bool:
    """JS-wall только если нет /status/ ссылок (иначе парсим частичный таймлайн)."""
    if not html or not is_x_page_blocked_text(html):
        return False
    return not html_has_x_status_links(html)


_SVG_STUB_RE = re.compile(
    r"m\d+\.\d+\s*20\.54|l10\.9|l10\.97|aria-l|viewbox=\"0 0 24",
    re.IGNORECASE,
)


def is_x_dom_garbage_text(text: str) -> bool:
    if is_x_page_blocked_text(text):
        return True
    lc = text.lower()
    if "path d=" in lc or "<path d" in lc or "viewbox=\"0 0 24 24\"" in lc:
        return True
    return bool(_SVG_STUB_RE.search(lc))


def compact_status_tokens(text: str, status_id: str | None) -> str:
    if not status_id:
        return normalize_text(text)
    out = re.sub(rf"(?:status:{status_id}\s*)+", f"status:{status_id} ", text, flags=re.IGNORECASE)
    return normalize_text(out)


def _html_fragment_to_plain_text(html_fragment: str) -> str:
    t = _HTML_SCRIPT_RE.sub(" ", html_fragment or "")
    t = _HTML_STYLE_RE.sub(" ", t)
    t = _HTML_TAG_RE.sub(" ", t)
    return normalize_text(t)


def extract_x_tweet_text_from_html(html: str) -> str:
    """Извлекает текст поста из HTML таймлайна или страницы /status/."""
    if not html:
        return ""
    candidates: list[str] = []
    for m in _TWEET_TEXT_BLOCK_RE.finditer(html):
        plain = _html_fragment_to_plain_text(m.group(1))
        if not plain or len(plain) < 8:
            continue
        if is_x_page_blocked_text(plain) or is_x_dom_garbage_text(plain):
            continue
        candidates.append(plain)
    if candidates:
        return max(candidates, key=len)
    plain = _html_fragment_to_plain_text(html)
    if plain and len(plain) >= 20 and not is_x_page_blocked_text(plain) and not is_x_dom_garbage_text(plain):
        return plain[:2000]
    return ""


def sanitize_x_post_text(text: str, *, status_link: str = "", max_chars: int = 400) -> str:
    """Убирает DOM/JS-wall; для пустого контента оставляет handle + status id."""
    raw = normalize_text(text)
    handle_m = re.search(r"@([A-Za-z0-9_]{2,})", raw)
    time_m = re.search(
        r"(?:·|•)\s*(\d+\s*(?:m|h|d)|[A-Za-z]{3,9}\s+\d{1,2}(?:,\s*\d{4})?)",
        raw,
    )
    if is_x_page_blocked_text(raw):
        raw = ""
    cleaned = _X_DOM_NOISE_RE.sub(" ", raw)
    cleaned = re.sub(r'[<>"\';)\(]{2,}', " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    status_id = x_status_id_from_url(status_link)
    if not handle_m:
        handle_m = re.search(r"@([A-Za-z0-9_]{2,})", cleaned)
    if not time_m:
        time_m = re.search(
            r"(?:·|•)\s*(\d+\s*(?:m|h|d)|[A-Za-z]{3,9}\s+\d{1,2}(?:,\s*\d{4})?)",
            cleaned,
        )
    if _SVG_STUB_RE.search(cleaned):
        cleaned = _X_DOM_NOISE_RE.sub(" ", cleaned)
        cleaned = re.sub(r'[<>"\';)\(]{2,}', " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned or len(cleaned) < 12 or is_x_dom_garbage_text(cleaned):
        parts: list[str] = []
        if handle_m:
            parts.append(f"@{handle_m.group(1)}")
        if time_m:
            parts.append(time_m.group(1))
        if status_id:
            parts.append(f"status:{status_id}")
        cleaned = " ".join(parts) or (f"X status {status_id}" if status_id else "")
    elif status_id and status_id not in cleaned:
        cleaned = f"{cleaned} status:{status_id}"
    limit = max(80, int(max_chars or 400))
    return compact_status_tokens(cleaned[:limit], status_id)


def keep_despite_vector_duplicate_flag(item: dict) -> bool:
    """Разные посты X (уникальный status id) не отбрасываем как vector-дубликаты."""
    sk = str(item.get("semantic_key") or "")
    if sk.startswith("xst_"):
        return True
    url = str(item.get("source_url") or item.get("source_url_original") or "")
    return bool(x_status_id_from_url(url))


def build_x_embedding_text(
    *,
    title: str,
    body: str = "",
    full_text: str = "",
    source_url: str = "",
    source_feed: str = "",
    min_fulltext_chars: int = 40,
) -> tuple[str, str]:
    """Текст для embedding: без JS-wall и без сырого DOM в fulltext."""
    status_id = x_status_id_from_url(source_url)
    safe_title = sanitize_x_post_text(title, status_link=source_url)
    candidate = full_text or body
    if candidate and not is_x_page_blocked_text(candidate) and not is_x_dom_garbage_text(candidate):
        candidate = sanitize_x_post_text(candidate, status_link=source_url)
    else:
        candidate = ""
    status_in_title = bool(status_id and f"status:{status_id}" in safe_title.lower())
    status_prefix = "" if status_in_title else (f" status:{status_id}" if status_id else "")
    if candidate and len(candidate) >= min_fulltext_chars:
        clipped = compact_status_tokens(candidate[:1400], status_id)
        base = f"{safe_title}{status_prefix} {clipped}".strip()
        if source_url and source_url not in base:
            return f"{base} {source_url}".strip(), "full_text"
        return base, "full_text"
    if status_id or "/status/" in source_url:
        parts = [p for p in (safe_title, status_prefix.strip(), source_url or source_feed) if p]
        merged = compact_status_tokens(" ".join(parts), status_id)
        return merged, "title_feed"
    return f"{safe_title}. {source_feed}".strip(), "title_feed"
