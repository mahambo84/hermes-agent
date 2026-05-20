#!/usr/bin/env python3
"""Export Playwright storage_state for X.com from Chromium user profile or headed login."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
DEFAULT_OUT = HERMES / "digest" / "runtime" / "browser_sessions" / "x_com_storage_state.json"
WEB_RENDER_OUT = HERMES / "services" / "web_render" / "profiles" / "x.com.state.json"
DEFAULT_CHROMIUM = Path.home() / ".config" / "chromium"
X_LOGIN_PROFILE = HERMES / "digest" / "runtime" / "browser_sessions" / "chromium_x_profile"
LOGIN_WAIT_SEC = int(os.environ.get("X_LOGIN_WAIT_SEC", "900"))


def resolve_chromium_user_data(path: Path) -> tuple[Path, str]:
    """Map ~/.config/chromium or .../Default to (user_data_dir, profile_directory)."""
    resolved = path.expanduser().resolve()
    if resolved.name in {"Default", "Guest Profile"} or resolved.name.startswith("Profile "):
        return resolved.parent, resolved.name
    if (resolved / "Default").is_dir():
        return resolved, "Default"
    return resolved, "Default"


def is_system_chromium_path(user_dir: Path) -> bool:
    user_data_dir, _ = resolve_chromium_user_data(user_dir)
    return user_data_dir.resolve() == DEFAULT_CHROMIUM.resolve()


def _cookie_to_playwright(cookie) -> dict:
    same_site = "Lax"
    if cookie._rest.get("HttpOnly"):
        pass
    ss = (cookie._rest.get("SameSite") or "").lower()
    if ss in {"none", "no_restriction"}:
        same_site = "None"
    elif ss == "strict":
        same_site = "Strict"
    domain = cookie.domain
    if domain and not domain.startswith("."):
        domain = f".{domain}"
    secure = bool(cookie.secure) or cookie._rest.get("Secure") is not None
    return {
        "name": cookie.name,
        "value": cookie.value,
        "domain": domain,
        "path": cookie.path or "/",
        "expires": float(cookie.expires) if cookie.expires else -1,
        "httpOnly": bool(cookie._rest.get("HttpOnly")),
        "secure": secure,
        "sameSite": same_site,
    }


def export_from_system_chromium_cookies(
    user_data_dir: Path,
    out_path: Path,
    *,
    profile_directory: str = "Default",
) -> int:
    """Read decrypted cookies from system Chromium without launching Playwright on that profile."""
    try:
        import browser_cookie3
    except ImportError:
        print("browser-cookie3 not installed; run: python3 -m pip install browser-cookie3", file=sys.stderr)
        return 1

    cookies_db = user_data_dir / profile_directory / "Cookies"
    if not cookies_db.is_file():
        print(f"Cookies DB not found: {cookies_db}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    jar = browser_cookie3.chromium(cookie_file=str(cookies_db))
    cookies = [
        _cookie_to_playwright(c)
        for c in jar
        if "x.com" in c.domain or "twitter.com" in c.domain
    ]
    state = {"cookies": cookies, "origins": []}
    out_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    try:
        out_path.chmod(0o600)
    except OSError:
        pass
    return 0


def _has_auth_token(state_path: Path) -> bool:
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        cookies = data.get("cookies") or []
        names = {c.get("name") for c in cookies if isinstance(c, dict)}
        return "auth_token" in names
    except Exception:  # noqa: BLE001
        return False


def export_from_chromium(
    user_data_dir: Path,
    out_path: Path,
    *,
    headless: bool,
    profile_directory: str = "Default",
) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright not installed", file=sys.stderr)
        return 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    launch_args = [
        f"--profile-directory={profile_directory}",
        "--disable-blink-features=AutomationControlled",
    ]
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(user_data_dir),
            headless=headless,
            channel="chromium",
            args=launch_args,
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


def chromium_profile_has_auth_token(user_dir: Path) -> bool:
    """Detect auth_token row in Chromium SQLite (value may be encrypted)."""
    user_data_dir, profile_directory = resolve_chromium_user_data(user_dir)
    cookies_db = user_data_dir / profile_directory / "Cookies"
    if not cookies_db.is_file():
        return False
    try:
        import sqlite3

        conn = sqlite3.connect(f"file:{cookies_db}?mode=ro", uri=True)
        row = conn.execute(
            "SELECT 1 FROM cookies WHERE name = 'auth_token' AND host_key LIKE '%x.com%' LIMIT 1",
        ).fetchone()
        conn.close()
        return row is not None
    except Exception:  # noqa: BLE001
        return False


def _chromium_binary() -> str:
    for name in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return "/usr/bin/chromium"


def interactive_login(out_path: Path, *, timeout_sec: int = LOGIN_WAIT_SEC) -> int:
    """Open system Chromium once; user logs in manually; export cookies (no Playwright polling)."""
    _ = timeout_sec
    display = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    if not display:
        print("Set DISPLAY=:0 (graphical session required for --login)", file=sys.stderr)
        return 1

    X_LOGIN_PROFILE.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    profile_marker = str(X_LOGIN_PROFILE.resolve())

    print("", file=sys.stderr)
    print("=== Вход в X (без автообновления) ===", file=sys.stderr)
    print("1. Сейчас откроется одно окно Chromium.", file=sys.stderr)
    print("2. Войдите в X (логин и пароль), дождитесь ленты.", file=sys.stderr)
    print("3. Полностью закройте Chromium.", file=sys.stderr)
    print("4. Вернитесь в терминал и нажмите Enter.", file=sys.stderr)
    print(f"   Профиль: {X_LOGIN_PROFILE}", file=sys.stderr)
    print("", file=sys.stderr)

    env = {**os.environ, "DISPLAY": display}
    proc = subprocess.Popen(
        [
            _chromium_binary(),
            f"--user-data-dir={X_LOGIN_PROFILE}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            "https://x.com",
        ],
        env=env,
    )

    try:
        input("Нажмите Enter после входа в X и закрытия Chromium... ")
    except (EOFError, KeyboardInterrupt):
        print("Отменено.", file=sys.stderr)
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        return 1

    if proc.poll() is None:
        print("Закрываю Chromium...", file=sys.stderr)
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)

    subprocess.run(
        ["pkill", "-f", f"user-data-dir={profile_marker}"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2)

    rc = export_from_system_chromium_cookies(
        X_LOGIN_PROFILE,
        out_path,
        profile_directory="Default",
    )
    if rc != 0:
        return rc
    if not _has_auth_token(out_path):
        print("auth_token не найден. Повторите вход.", file=sys.stderr)
        return 2
    print("Сессия X сохранена.", file=sys.stderr)
    return 0


def finalize_export(out_path: Path, *, copy_web_render: bool) -> int:
    if copy_web_render:
        WEB_RENDER_OUT.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_path, WEB_RENDER_OUT)
    ok = _has_auth_token(out_path)
    print(json.dumps({"out": str(out_path), "auth_token_present": ok}, ensure_ascii=False))
    return 0 if ok else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Export X.com storage_state for Hermes digest")
    parser.add_argument("--from-chromium", nargs="?", const=str(DEFAULT_CHROMIUM), metavar="USER_DATA_DIR")
    parser.add_argument("--login", action="store_true", help="Headed login into dedicated Hermes Chromium profile")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--copy-web-render", action="store_true", default=True)
    parser.add_argument("--chromium-headless", action="store_true")
    args = parser.parse_args()

    if args.login:
        rc = interactive_login(args.out)
        if rc != 0:
            return rc
        return finalize_export(args.out, copy_web_render=args.copy_web_render)

    if not args.from_chromium:
        print("Use --from-chromium [USER_DATA_DIR] or --login", file=sys.stderr)
        return 1

    user_dir = Path(args.from_chromium).expanduser()
    if not user_dir.is_dir():
        print(f"Chromium profile not found: {user_dir}", file=sys.stderr)
        return 1

    user_data_dir, profile_directory = resolve_chromium_user_data(user_dir)
    if not user_data_dir.is_dir():
        print(f"Chromium user data dir not found: {user_data_dir}", file=sys.stderr)
        return 1

    if is_system_chromium_path(user_dir):
        print("Using cookie export from system Chromium (does not open Playwright on your profile).", file=sys.stderr)
        rc = export_from_system_chromium_cookies(
            user_data_dir,
            args.out,
            profile_directory=profile_directory,
        )
    else:
        headless = args.chromium_headless
        if not headless and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            headless = True
            print("No DISPLAY; using headless (auth_token may be missing)", file=sys.stderr)
        rc = export_from_chromium(
            user_data_dir,
            args.out,
            headless=headless,
            profile_directory=profile_directory,
        )
    if rc != 0:
        return rc

    return finalize_export(args.out, copy_web_render=args.copy_web_render)


if __name__ == "__main__":
    raise SystemExit(main())
