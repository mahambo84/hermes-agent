#!/usr/bin/env python3
"""Chromium fallback для anti-bot и JS-heavy источников."""

from __future__ import annotations

import json
import os
import re
import sys
from time import perf_counter
from urllib.parse import urljoin, urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

SEARCH_SELECTORS = (
    "input[type='search']",
    "input[name*='search' i]",
    "input[id*='search' i]",
    "input[placeholder*='search' i]",
    "input[placeholder*='поиск' i]",
    "form[role='search'] input",
)
SEARCH_TRIGGER_SELECTORS = (
    "button[aria-label*='Поиск' i]",
    "button[aria-label*='Search' i]",
    "button[class*='search' i]",
    "a[aria-label*='Поиск' i]",
    "a[aria-label*='Search' i]",
)
HUMAN_CHECK_SELECTORS = (
    "text=/i\\s*am\\s*human/i",
    "text=/i\\s*'\\s*m\\s*human/i",
    "text=/verify\\s*you\\s*are\\s*human/i",
    "text=/i\\s*am\\s*not\\s*a\\s*robot/i",
    "input[type='checkbox']",
)
ARTICLE_PATH_RE = re.compile(r"/\d{4}/\d{1,2}/\d{1,2}/|/news/|/article/|/world/|/politics/", re.IGNORECASE)
TASS_ARTICLE_PATH_RE = re.compile(
    r"^/(politika|ekonomika|obschestvo|proisshestviya|mezhdunarodnaya-panorama|armiya-i-opk|kultura|sport)/\d+$",
    re.IGNORECASE,
)
SKIP_PATH_RE = re.compile(r"/spec/|/info/|/photo/|/video/|/galereya/", re.IGNORECASE)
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
DEFAULT_CHROMIUM_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _looks_like_human_challenge(html: str) -> bool:
    text = (html or "").lower()
    markers = (
        "captcha",
        "cloudflare",
        "cf-challenge",
        "verify you are human",
        "i am human",
        "are you a robot",
        "datadome",
    )
    return any(marker in text for marker in markers)


def _try_human_check(page) -> tuple[bool, bool]:
    attempted = False
    for selector in HUMAN_CHECK_SELECTORS:
        try:
            locator = page.locator(selector).first
            if locator.count() == 0:
                continue
            attempted = True
            locator.click(timeout=1500, force=True)
            page.wait_for_timeout(1500)
            break
        except Exception:
            continue
    content = page.content() or ""
    solved = attempted and not _looks_like_human_challenge(content)
    return attempted, solved


def _run_site_search(page, query: str) -> tuple[bool, str | None]:
    if not query:
        return False, None
    for trigger in SEARCH_TRIGGER_SELECTORS:
        try:
            opener = page.locator(trigger).first
            if opener.count() == 0:
                continue
            opener.click(timeout=1500)
            page.wait_for_timeout(600)
            break
        except Exception:
            continue
    for selector in SEARCH_SELECTORS:
        try:
            box = page.locator(selector).first
            if box.count() == 0:
                continue
            box.click(timeout=2000)
            box.fill(query, timeout=3000)
            page.keyboard.press("Enter")
            page.wait_for_timeout(2500)
            return True, selector
        except Exception:
            continue
    return False, None


def _is_article_link(base_domain: str, href: str) -> bool:
    parsed = urlparse(href)
    path = (parsed.path or "").lower()
    if parsed.scheme not in {"http", "https"}:
        return False
    if parsed.netloc.lower() and parsed.netloc.lower() != base_domain:
        return False
    if not path or path == "/" or SKIP_PATH_RE.search(path):
        return False
    base_no_www = base_domain.removeprefix("www.")
    for domain_key, patterns in DOMAIN_ARTICLE_PATTERNS.items():
        if domain_key in base_no_www:
            return any(p.search(path) for p in patterns)
    if "tass.ru" in base_no_www:
        return bool(TASS_ARTICLE_PATH_RE.search(path))
    return bool(ARTICLE_PATH_RE.search(path))


def _collect_links(page, base_url: str, limit: int) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    anchors = page.locator("a[href]")
    count = min(anchors.count(), 250)
    base_domain = (urlparse(base_url).netloc or "").lower()
    for idx in range(count):
        if len(out) >= limit:
            break
        try:
            a = anchors.nth(idx)
            href_raw = (a.get_attribute("href") or "").strip()
            if not href_raw:
                continue
            href = urljoin(base_url, href_raw).split("#", 1)[0]
            if href in seen:
                continue
            if not _is_article_link(base_domain, href):
                continue
            title = " ".join((a.inner_text(timeout=500) or "").split())[:320]
            if len(title) < 16:
                continue
            seen.add(href)
            out.append({"title": title, "link": href})
        except Exception:
            continue
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "missing_url_argument"}, ensure_ascii=False))
        return 2
    url = (sys.argv[1] or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        print(json.dumps({"ok": False, "error": "invalid_url"}, ensure_ascii=False))
        return 2

    query = (os.getenv("HERMES_BROWSER_SEARCH_QUERY", "ukraine iran israel russia nato").strip())
    if len(sys.argv) >= 3 and (sys.argv[2] or "").strip():
        query = (sys.argv[2] or "").strip()
    max_links = max(1, int(os.getenv("HERMES_BROWSER_MAX_LINKS", "6").strip() or "6"))
    headless = (os.getenv("HERMES_BROWSER_HEADLESS", "1").strip() not in {"0", "false", "False"})
    user_agent = (os.getenv("HERMES_BROWSER_USER_AGENT", DEFAULT_CHROMIUM_UA).strip())
    slow_mo_ms = max(0, int(os.getenv("HERMES_BROWSER_SLOW_MO_MS", "0").strip() or "0"))
    keep_open_sec = max(0, int(os.getenv("HERMES_BROWSER_KEEP_OPEN_SEC", "0").strip() or "0"))

    started = perf_counter()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=headless,
                slow_mo=slow_mo_ms,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                    "--no-sandbox",
                ],
            )
            context = browser.new_context(
                ignore_https_errors=True,
                user_agent=user_agent,
                locale="ru-RU",
                timezone_id="Europe/Moscow",
                viewport={"width": 1366, "height": 900},
            )
            context.set_extra_http_headers(
                {
                    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                    "Upgrade-Insecure-Requests": "1",
                }
            )
            page = context.new_page()
            page.add_init_script(
                """
                Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                Object.defineProperty(navigator, 'language', { get: () => 'ru-RU' });
                Object.defineProperty(navigator, 'languages', { get: () => ['ru-RU', 'ru', 'en-US', 'en'] });
                """
            )
            page.set_default_timeout(15000)
            response = page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1800)
            content = page.content() or ""
            challenge_detected = _looks_like_human_challenge(content)
            human_attempted = False
            human_verified = False
            if challenge_detected:
                human_attempted, human_verified = _try_human_check(page)

            search_used, search_selector = _run_site_search(page, query)
            collected = _collect_links(page, page.url, max_links)
            if keep_open_sec > 0:
                page.wait_for_timeout(keep_open_sec * 1000)
            title = (page.title() or "").strip()
            status_code = getattr(response, "status", None) if response else None
            payload = {
                "ok": True,
                "url": url,
                "final_url": page.url,
                "status_code": status_code,
                "title": title[:180],
                "challenge_detected": challenge_detected,
                "human_check_attempted": human_attempted,
                "human_check_verified": human_verified,
                "search_used": search_used,
                "search_selector": search_selector,
                "search_query": query,
                "items": collected,
                "elapsed_ms": int((perf_counter() - started) * 1000),
            }
            print(json.dumps(payload, ensure_ascii=False))
            context.close()
            browser.close()
            return 0
    except PlaywrightTimeoutError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "url": url,
                    "error": f"timeout:{str(exc)[:180]}",
                    "elapsed_ms": int((perf_counter() - started) * 1000),
                },
                ensure_ascii=False,
            )
        )
        return 1
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {
                    "ok": False,
                    "url": url,
                    "error": str(exc)[:220],
                    "elapsed_ms": int((perf_counter() - started) * 1000),
                },
                ensure_ascii=False,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
