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


def normalize_text(value: str) -> str:
    return " ".join(str(value or "").split())


def x_status_id_from_url(url: str) -> str | None:
    m = re.search(r"/status/(\d+)", normalize_text(url), re.IGNORECASE)
    return m.group(1) if m else None


def is_x_page_blocked_text(text: str) -> bool:
    """Страница X без JS / login wall (текст из noscript в HTML)."""
    lc = normalize_text(text).lower()
    return any(marker in lc for marker in _X_PAGE_BLOCKED_MARKERS)


def is_x_dom_garbage_text(text: str) -> bool:
    if is_x_page_blocked_text(text):
        return True
    lc = text.lower()
    return "path d=" in lc or "<path d" in lc or "viewbox=\"0 0 24 24\"" in lc


def sanitize_x_post_text(text: str, *, status_link: str = "") -> str:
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
    return cleaned[:400]


def build_x_embedding_text(
    *,
    title: str,
    body: str = "",
    full_text: str = "",
    source_url: str = "",
    source_feed: str = "",
    min_fulltext_chars: int = 120,
) -> tuple[str, str]:
    """Текст для embedding: без JS-wall и без сырого DOM в fulltext."""
    status_id = x_status_id_from_url(source_url)
    safe_title = sanitize_x_post_text(title, status_link=source_url)
    candidate = full_text or body
    if candidate and not is_x_page_blocked_text(candidate) and not is_x_dom_garbage_text(candidate):
        candidate = sanitize_x_post_text(candidate, status_link=source_url)
    else:
        candidate = ""
    status_prefix = f" status:{status_id}" if status_id else ""
    if candidate and len(candidate) >= min_fulltext_chars:
        clipped = candidate[:1400]
        base = f"{safe_title}.{status_prefix} {clipped}".strip()
        if source_url and "/status/" in source_url:
            return f"{base} {source_url}".strip(), "full_text"
        return base, "full_text"
    if status_id or "/status/" in source_url:
        return f"{safe_title}.{status_prefix} {source_url or source_feed}".strip(), "title_feed"
    return f"{safe_title}. {source_feed}".strip(), "title_feed"
