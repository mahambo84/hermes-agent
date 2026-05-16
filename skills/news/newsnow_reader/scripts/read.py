#!/usr/bin/env python3
"""
NewsNow Reader: устойчивый сбор сигналов с деградацией без критичных зависимостей.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from html import unescape
from typing import Dict, List

SECTIONS = [
    "https://www.newsnow.co.uk/h/",
    "https://www.newsnow.co.uk/h/World+News",
    "https://www.newsnow.co.uk/h/Hot+Topics",
    "https://www.newsnow.co.uk/h/World+News/War+and+Terrorism/Military+%28World%29",
    "https://www.newsnow.co.uk/h/World+News/Middle+East",
    "https://www.newsnow.co.uk/h/Technology",
]
KEYWORDS = (
    "war", "military", "defense", "security", "conflict", "troops", "drone", "missile",
    "sanctions", "iran", "ukraine", "russia", "nato", "israel", "hamas", "hezbollah", "taliban",
    "army", "navy", "air force", "siege", "strike", "attack", "invasion", "occupation",
    "president", "minister", "diplomacy", "treaty", "agreement", "peace", "ceasefire",
)
LINK_RE = re.compile(
    r'<a[^>]+href=["\'](?P<href>https?://[^"\']+|/A/[^"\']+)["\'][^>]*>(?P<title>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
TAG_RE = re.compile(r"<[^>]+>")


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def _fetch(url: str) -> tuple[bool, str, str]:
    try:
        result = subprocess.run(
            [
                "curl", "-sS", "-L", "-A", "Mozilla/5.0",
                "-H", "Accept-Encoding: identity",
                "-H", "Accept-Charset: utf-8",
                "--max-time", "25",
                url,
            ],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            return False, "", f"http_error:curl_exit_{result.returncode}"
        html = result.stdout.decode("utf-8", errors="ignore")
        if not html.strip():
            return False, "", "parse_error:empty_body"
        return True, html, ""
    except subprocess.TimeoutExpired:
        return False, "", "timeout"
    except Exception as exc:  # noqa: BLE001
        return False, "", f"http_error:{exc}"


def _as_absolute(href: str) -> str:
    href = _norm(href)
    if href.startswith("/A/"):
        return f"https://www.newsnow.co.uk{href}"
    return href


def _parse_with_bs4(html: str) -> List[Dict[str, str]]:
    try:
        from bs4 import BeautifulSoup  # type: ignore
    except Exception:
        return []
    soup = BeautifulSoup(html, "html.parser")
    out: List[Dict[str, str]] = []
    for node in soup.find_all("a", href=True):
        href = _as_absolute(node.get("href", ""))
        if "/A/" not in href:
            continue
        title = _norm(node.get_text(" ", strip=True))
        if not title:
            continue
        out.append({"title": title, "url": href, "source": "NewsNow", "time": datetime.now(timezone.utc).strftime("%H:%M")})
    return out


def _parse_with_regex(html: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for match in LINK_RE.finditer(html):
        href = _as_absolute(match.group("href"))
        if "/A/" not in href:
            continue
        title = _norm(unescape(TAG_RE.sub(" ", match.group("title"))))
        if not title:
            continue
        out.append({"title": title, "url": href, "source": "NewsNow", "time": datetime.now(timezone.utc).strftime("%H:%M")})
    return out


def _filter_relevant(items: List[Dict[str, str]]) -> List[Dict[str, str]]:
    filtered = []
    for item in items:
        text = f"{item.get('title', '')} {item.get('url', '')}".lower()
        if any(kw in text for kw in KEYWORDS):
            filtered.append(item)
    return filtered


def _format_output(items: List[Dict[str, str]]) -> str:
    if not items:
        return "Нет актуальных релевантных новостей."
    lines = []
    for item in items:
        lines.append(f"[Источник] {item['title']} ({item['time']}) - {item['url']}")
    return "\n".join(lines)


def main() -> int:
    all_items: List[Dict[str, str]] = []
    errors: List[str] = []
    parser_mode = "regex_fallback"
    bs4_available = True
    try:
        import bs4  # noqa: F401
        parser_mode = "bs4"
    except Exception:
        bs4_available = False
        errors.append("dependency_missing:beautifulsoup4")

    for url in SECTIONS:
        ok, html, err = _fetch(url)
        if not ok:
            errors.append(err or "http_error:unknown")
            continue
        parsed = _parse_with_bs4(html) if bs4_available else []
        if not parsed:
            parsed = _parse_with_regex(html)
        all_items.extend(parsed)

    relevant = _filter_relevant(all_items)
    unique = {}
    for item in relevant:
        unique[item["url"]] = item
    result_items = list(unique.values())[:20]
    status = "ok" if result_items else "error"
    payload = {
        "status": status,
        "parser_mode": parser_mode,
        "items_total": len(result_items),
        "errors": sorted(set(errors)),
        "output": _format_output(result_items),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
