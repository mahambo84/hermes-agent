"""Общая инфраструктура для агрегаторов NewsNow / Dahab.pro.

* fetch_section(url, profile_yaml) — забрать страницу через web_render
* extract_links(html, selector) — выдрать ссылки на оригиналы
* expand_redirect(href) — пройти redirect /A/<id> до фактического URL
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path
from typing import Iterable

import yaml

WEB_RENDER_URL = "http://127.0.0.1:8090"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"

# * Профили, которые принимает services/web_render/app.py (RenderRequest.fetch_profile).
_WEB_RENDER_FETCH_PROFILES = frozenset(
    {
        "static_http",
        "playwright_local",
        "playwright_stealth",
        "playwright_stealth_geo",
        "flaresolverr",
    }
)
# ! В каталоге иногда путают collection_mode (browser_chromium) с fetch_profile.
_LEGACY_FETCH_PROFILE_ALIASES = {
    "browser_chromium": "playwright_stealth",
    "browser": "playwright_stealth",
}


def normalize_web_render_fetch_profile(fetch_profile: str) -> str:
    """Приводит fetch_profile каталога к значению, допустимому для POST /render."""
    raw = (fetch_profile or "").strip().lower()
    if raw in _LEGACY_FETCH_PROFILE_ALIASES:
        return _LEGACY_FETCH_PROFILE_ALIASES[raw]
    if raw in _WEB_RENDER_FETCH_PROFILES:
        return raw
    return "playwright_stealth"

LINK_PATTERN = re.compile(
    r'<a[^>]+href=["\'](?P<href>[^"\']+)["\'][^>]*>(?P<title>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
TAG_PATTERN = re.compile(r"<[^>]+>")


def load_profile(path: Path | str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def render_section(url: str, *, fetch_profile: str = "playwright_stealth", timeout_s: int = 25) -> dict:
    """Запрос к web_render. Если сервис недоступен — возвращаем error."""
    profile = normalize_web_render_fetch_profile(fetch_profile)
    body = json.dumps(
        {
            "url": url,
            "mode": "html",
            "fetch_profile": profile,
            "simulate_human": True,
            "persistent": True,
            "accept_cookies": True,
            "timeout_s": int(timeout_s),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{WEB_RENDER_URL}/render",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s + 10) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8") or "{}")
        return data
    except Exception as exc:  # noqa: BLE001
        return {"error": f"web_render_unavailable:{exc}"}


def extract_links(html: str, base_url: str, max_links: int = 25) -> list[dict]:
    """Парсинг ссылок без BeautifulSoup — стабильно при битом HTML."""
    out: list[dict] = []
    seen: set[str] = set()
    for match in LINK_PATTERN.finditer(html or ""):
        href = match.group("href").strip()
        title = unescape(TAG_PATTERN.sub("", match.group("title"))).strip()
        if not href or not title:
            continue
        if href.startswith("/"):
            href = urllib.parse.urljoin(base_url, href)
        if not href.startswith("http"):
            continue
        if href in seen:
            continue
        seen.add(href)
        out.append({"url": href, "title": title})
        if len(out) >= max_links:
            break
    return out


def expand_redirect(href: str, *, timeout_s: int = 8) -> str | None:
    """Следовать redirect (например /A/<id>). Возвращает финальный URL."""
    try:
        req = urllib.request.Request(href, headers={"User-Agent": USER_AGENT}, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            return getattr(resp, "url", href)
    except Exception:  # noqa: BLE001
        return href


def rate_limit_sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def collect_aggregator(profile: dict) -> dict:
    """Прогон одного профиля агрегатора. Возвращает items + meta."""
    items: list[dict] = []
    errors: list[dict] = []
    rate = float(profile.get("rate_limit_seconds", 30))
    fetch_profile = profile.get("fetch_profile", "playwright_stealth")
    expand = bool(profile.get("expand_links", True))
    max_per = int(profile.get("expand_max_per_section", 25))
    for section in profile.get("categories", []):
        url = section.get("url")
        if not url:
            continue
        rendered = render_section(url, fetch_profile=fetch_profile, timeout_s=30)
        if rendered.get("error"):
            errors.append({"section": section.get("id"), "url": url, "error": rendered["error"]})
            continue
        html = rendered.get("html") or rendered.get("text") or ""
        links = extract_links(html, base_url=profile.get("url_root", url), max_links=max_per)
        if expand:
            for link in links:
                link["original_url"] = expand_redirect(link["url"])
        items.append(
            {
                "section": section.get("id"),
                "section_url": url,
                "links_count": len(links),
                "links": links,
            }
        )
        rate_limit_sleep(rate)
    return {
        "aggregator": profile.get("aggregator"),
        "items": items,
        "errors": errors,
    }
