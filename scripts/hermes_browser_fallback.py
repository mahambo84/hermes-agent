#!/usr/bin/env python3
"""Chromium fallback для anti-bot и JS-heavy источников."""

from __future__ import annotations

import json
import sys
from time import perf_counter

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "missing_url_argument"}, ensure_ascii=False))
        return 2
    url = (sys.argv[1] or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        print(json.dumps({"ok": False, "error": "invalid_url"}, ensure_ascii=False))
        return 2

    started = perf_counter()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.set_default_timeout(15000)
            response = page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1200)
            title = (page.title() or "").strip()
            status_code = getattr(response, "status", None) if response else None
            payload = {
                "ok": True,
                "url": url,
                "status_code": status_code,
                "title": title[:180],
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
