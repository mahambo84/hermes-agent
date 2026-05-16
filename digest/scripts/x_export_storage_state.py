#!/usr/bin/env python3
"""Export Playwright storage_state for X.com from Chromium user profile or headed login."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_OUT = HERMES / "digest" / "runtime" / "browser_sessions" / "x_com_storage_state.json"
WEB_RENDER_OUT = HERMES / "services" / "web_render" / "profiles" / "x.com.state.json"
DEFAULT_CHROMIUM = Path.home() / ".config" / "chromium"


def _has_auth_token(state_path: Path) -> bool:
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        cookies = data.get("cookies") or []
        names = {c.get("name") for c in cookies if isinstance(c, dict)}
        return "auth_token" in names
    except Exception:  # noqa: BLE001
        return False


def export_from_chromium(user_data_dir: Path, out_path: Path, *, headless: bool) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright not installed", file=sys.stderr)
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(user_data_dir),
            headless=headless,
            channel="chromium",
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=60000)
            ctx.storage_state(path=str(out_path))
        finally:
            ctx.close()
    try:
        out_path.chmod(0o600)
    except OSError:
        pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Export X.com storage_state for Hermes digest")
    parser.add_argument("--from-chromium", nargs="?", const=str(DEFAULT_CHROMIUM), metavar="USER_DATA_DIR")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--copy-web-render", action="store_true", default=True)
    parser.add_argument("--chromium-headless", action="store_true")
    args = parser.parse_args()

    if not args.from_chromium:
        print("Use --from-chromium [USER_DATA_DIR]", file=sys.stderr)
        return 1

    user_dir = Path(args.from_chromium).expanduser()
    if not user_dir.is_dir():
        print(f"Chromium profile not found: {user_dir}", file=sys.stderr)
        return 1

    headless = args.chromium_headless
    if not headless and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        headless = True
        print("No DISPLAY; using headless (auth_token may be missing)", file=sys.stderr)

    rc = export_from_chromium(user_dir, args.out, headless=headless)
    if rc != 0:
        return rc

    if args.copy_web_render:
        WEB_RENDER_OUT.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.out, WEB_RENDER_OUT)

    ok = _has_auth_token(args.out)
    print(json.dumps({"out": str(args.out), "auth_token_present": ok}, ensure_ascii=False))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
