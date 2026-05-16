"""Hermes web_render — локальный сервис рендеринга страниц.

Назначение:
* Заменить внешний Jina AI Reader: брать любую URL, возвращать «человеческий»
  HTML/Markdown/текст и метаданные.
* Поддержать несколько fetch-профилей: статический HTTP, Playwright, stealth-Playwright,
  с гео-привязкой через VPN-профили (управляется снаружи через vpn_controller).
* Сохранять persistent context per-domain (cookies + storage), эмулировать поведение
  человека (mouse-jitter, scroll, clicks).

Эндпоинты:
* GET /healthz                — проверка
* POST /render                — основной рендер: {url, mode, fetch_profile, ...}

Запуск:
    /home/maksim/.hermes/services/web_render/venv/bin/python -m uvicorn \\
        app:app --host 127.0.0.1 --port 8090

Безопасность:
* Биндимся ТОЛЬКО на 127.0.0.1 — внешние клиенты не пускаем.
* Persistent contexts хранятся в ./profiles/, права 700.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from playwright.async_api import (  # type: ignore
    Browser,
    BrowserContext,
    Page,
    async_playwright,
)

try:
    from playwright_stealth import Stealth  # type: ignore

    STEALTH_AVAILABLE = True
except ImportError:  # noqa: BLE001
    STEALTH_AVAILABLE = False
    Stealth = None  # type: ignore[assignment, misc]


logger = logging.getLogger("hermes.web_render")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

PROFILES_DIR = Path(os.environ.get(
    "WEB_RENDER_PROFILES_DIR",
    "/home/maksim/.hermes/services/web_render/profiles",
))
PROFILES_DIR.mkdir(parents=True, exist_ok=True)
try:
    PROFILES_DIR.chmod(0o700)
except OSError:
    pass

UA_POOL = [
    # ! Современный Chrome/Edge на Linux — обязан совпадать с тем UA, что
    # ! Playwright заявляет в Chromium fingerprint.
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
]

# * Глобальные ресурсы (создаются в lifespan).
_play = None
_chromium: Browser | None = None
_contexts: dict[str, BrowserContext] = {}
_context_lock = asyncio.Lock()
# ? Stealth применяется к async_playwright плейсхолдером в start.
_stealth = Stealth() if STEALTH_AVAILABLE else None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _play, _chromium
    logger.info("starting playwright; stealth=%s", STEALTH_AVAILABLE)
    pw = async_playwright()
    _play = await pw.start()
    _chromium = await _play.chromium.launch(
        headless=True,
        args=[
            "--no-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
        ],
    )
    yield
    logger.info("stopping playwright")
    for ctx in list(_contexts.values()):
        try:
            await ctx.close()
        except Exception:  # noqa: BLE001
            pass
    if _chromium is not None:
        await _chromium.close()
    if _play is not None:
        await _play.stop()


app = FastAPI(title="Hermes web_render", lifespan=lifespan)


class RenderRequest(BaseModel):
    url: str
    mode: Literal["html", "text", "markdown"] = "text"
    fetch_profile: Literal[
        "static_http",
        "playwright_local",
        "playwright_stealth",
        "playwright_stealth_geo",
        "flaresolverr",
    ] = "playwright_stealth"
    timeout_s: int = Field(default=30, ge=5, le=120)
    wait_for_selector: str | None = None
    simulate_human: bool = True
    persistent: bool = True
    custom_headers: dict[str, str] | None = None
    # ! I1: geo_profile — подсказка для логирования; реальное переключение
    # ! VPN делает digest/scripts/vpn_controller.py до вызова /render.
    geo_profile: str | None = None
    accept_cookies: bool = True
    # * Явный путь к Playwright storage_state (например X.com после headed-логина).
    storage_state_path: str | None = None


class RenderResponse(BaseModel):
    status: int
    final_url: str
    elapsed_ms: int
    fetch_profile: str
    title: str | None = None
    text: str | None = None
    html: str | None = None
    markdown: str | None = None
    error: str | None = None


def _domain(url: str) -> str:
    try:
        return urlparse(url).hostname or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _vpn_proxy_kwargs() -> dict | None:
    """! L4: при активном XRay-туннеле передаём SOCKS5 в Playwright.

    * Читаем `digest/runtime/vpn_proxy.json` через общий хелпер.
    * При backend=awg прокси не нужен — туннель работает на уровне ОС.
    """
    try:
        import sys as _sys
        _sys.path.insert(0, "/home/maksim/.hermes/digest/scripts")
        from _vpn_proxy import proxy_url_for_playwright  # type: ignore
        url = proxy_url_for_playwright()
    except Exception:  # noqa: BLE001
        return None
    if not url:
        return None
    return {"server": url}


async def _context_from_storage_state(storage_state_path: str) -> BrowserContext:
    """Эфемерный context с явным storage_state (X.com и др.)."""
    if _chromium is None:
        raise HTTPException(status_code=503, detail="playwright_not_ready")
    state = Path(storage_state_path)
    if not state.is_file():
        raise HTTPException(status_code=400, detail=f"storage_state_missing:{storage_state_path}")
    return await _chromium.new_context(
        user_agent=random.choice(UA_POOL),
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        storage_state=str(state),
        proxy=_vpn_proxy_kwargs(),
    )


async def _get_or_create_context(domain: str, persistent: bool) -> BrowserContext:
    """Persistent context per-domain ⇒ накопление cookies, кэш Cloudflare-clearance."""
    proxy_kwargs = _vpn_proxy_kwargs()
    if not persistent or _chromium is None:
        # ? Эфемерный context, без сохранения состояния.
        ctx = await _chromium.new_context(  # type: ignore[union-attr]
            user_agent=random.choice(UA_POOL),
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            proxy=proxy_kwargs,
        )
        return ctx
    async with _context_lock:
        if domain in _contexts:
            return _contexts[domain]
        # * Persistent: chromium создаёт BrowserContext поверх существующего
        # * Browser, но storage_state мы файлим вручную через storage_state path.
        state_path = PROFILES_DIR / f"{domain}.state.json"
        ctx = await _chromium.new_context(  # type: ignore[union-attr]
            user_agent=random.choice(UA_POOL),
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            storage_state=str(state_path) if state_path.exists() else None,
            proxy=proxy_kwargs,
        )
        _contexts[domain] = ctx
        return ctx


async def _save_context_state(domain: str, ctx: BrowserContext) -> None:
    state_path = PROFILES_DIR / f"{domain}.state.json"
    try:
        await ctx.storage_state(path=str(state_path))
        try:
            state_path.chmod(0o600)
        except OSError:
            pass
    except Exception:  # noqa: BLE001
        pass


async def _simulate_human(page: Page) -> None:
    """Микро-jitter мышью, плавный скролл, короткие паузы — анти-fingerprint."""
    try:
        await page.mouse.move(random.randint(60, 600), random.randint(60, 400))
        await asyncio.sleep(random.uniform(0.2, 0.6))
        for _ in range(random.randint(2, 5)):
            await page.mouse.wheel(0, random.randint(200, 600))
            await asyncio.sleep(random.uniform(0.3, 0.8))
        await page.mouse.move(random.randint(60, 1200), random.randint(60, 600))
        await asyncio.sleep(random.uniform(0.2, 0.5))
    except Exception:  # noqa: BLE001
        pass


# * Селекторы acceptance cookie-баннеров (наиболее распространённые
# * ru/en/de/fr формы). Смысл — кликнуть и получить устойчивые cookies в
# * persistent context, чтобы при следующем визите не было прерываний.
_COOKIE_ACCEPT_SELECTORS = [
    'button:has-text("Принять все")',
    'button:has-text("Принять")',
    'button:has-text("Согласен")',
    'button:has-text("Accept all")',
    'button:has-text("Accept All")',
    'button:has-text("Accept")',
    'button:has-text("Allow all")',
    'button:has-text("I agree")',
    'button:has-text("Agree")',
    'button:has-text("Got it")',
    'button:has-text("OK")',
    'button:has-text("Tout accepter")',
    'button:has-text("Alle akzeptieren")',
    '[data-testid="cookie-accept"]',
    '[id*="accept-cookies"]',
    '[id*="cookie-accept"]',
    '[class*="accept-cookies"]',
    '[aria-label*="Accept"]',
]


async def _accept_cookies(page: Page) -> bool:
    """Тыкаем по первому найденному cookie-acceptance селектору. Не падаем."""
    for sel in _COOKIE_ACCEPT_SELECTORS:
        try:
            locator = page.locator(sel).first
            if await locator.count() == 0:
                continue
            await locator.click(timeout=1500)
            await asyncio.sleep(random.uniform(0.2, 0.5))
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _to_markdown(html: str) -> str:
    """Лёгкий HTML → markdown без внешних зависимостей."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "svg"]):
        tag.decompose()
    parts: list[str] = []
    for h in soup.find_all(["h1", "h2", "h3", "h4"]):
        level = int(h.name[1])
        parts.append(f"{'#' * level} {h.get_text(strip=True)}")
    for p in soup.find_all("p"):
        text = p.get_text(strip=True)
        if text:
            parts.append(text)
    for li in soup.find_all("li"):
        text = li.get_text(strip=True)
        if text:
            parts.append(f"- {text}")
    return "\n\n".join(parts).strip()


def _to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "svg"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)


def _extract_title(html: str) -> str | None:
    try:
        soup = BeautifulSoup(html, "html.parser")
        if soup.title and soup.title.string:
            return soup.title.string.strip()
    except Exception:  # noqa: BLE001
        pass
    return None


async def _fetch_static_http(req: RenderRequest) -> RenderResponse:
    start = time.monotonic()
    headers = {"User-Agent": random.choice(UA_POOL)}
    if req.custom_headers:
        headers.update(req.custom_headers)
    try:
        async with httpx.AsyncClient(
            timeout=req.timeout_s, follow_redirects=True
        ) as client:
            resp = await client.get(req.url, headers=headers)
        html = resp.text
        title = _extract_title(html)
        elapsed = int((time.monotonic() - start) * 1000)
        out = RenderResponse(
            status=resp.status_code,
            final_url=str(resp.url),
            elapsed_ms=elapsed,
            fetch_profile=req.fetch_profile,
            title=title,
        )
        if req.mode == "html":
            out.html = html
        elif req.mode == "markdown":
            out.markdown = _to_markdown(html)
        else:
            out.text = _to_text(html)
        return out
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.monotonic() - start) * 1000)
        return RenderResponse(
            status=599,
            final_url=req.url,
            elapsed_ms=elapsed,
            fetch_profile=req.fetch_profile,
            error=f"static_http_failed: {exc}",
        )


async def _fetch_playwright(req: RenderRequest) -> RenderResponse:
    if _chromium is None:
        raise HTTPException(status_code=503, detail="playwright_not_ready")
    start = time.monotonic()
    domain = _domain(req.url)
    ephemeral_ctx = None
    if req.storage_state_path:
        ctx = await _context_from_storage_state(req.storage_state_path)
        ephemeral_ctx = ctx
    else:
        ctx = await _get_or_create_context(domain, persistent=req.persistent)
    page = await ctx.new_page()
    try:
        if _stealth is not None and req.fetch_profile in {"playwright_stealth", "playwright_stealth_geo"}:
            try:
                await _stealth.apply_stealth_async(page)
            except Exception:  # noqa: BLE001
                pass
        if req.custom_headers:
            await page.set_extra_http_headers(req.custom_headers)
        response = await page.goto(req.url, wait_until="domcontentloaded", timeout=req.timeout_s * 1000)
        if req.wait_for_selector:
            try:
                await page.wait_for_selector(req.wait_for_selector, timeout=req.timeout_s * 1000)
            except Exception:  # noqa: BLE001
                pass
        if req.accept_cookies:
            try:
                accepted = await _accept_cookies(page)
                if accepted:
                    logger.debug("cookie banner accepted on %s", domain)
            except Exception:  # noqa: BLE001
                pass
        if req.simulate_human:
            await _simulate_human(page)
        html = await page.content()
        final_url = page.url
        status = response.status if response is not None else 200
        title = await page.title() or _extract_title(html)
        elapsed = int((time.monotonic() - start) * 1000)
        out = RenderResponse(
            status=status,
            final_url=final_url,
            elapsed_ms=elapsed,
            fetch_profile=req.fetch_profile,
            title=title,
        )
        if req.mode == "html":
            out.html = html
        elif req.mode == "markdown":
            out.markdown = _to_markdown(html)
        else:
            out.text = _to_text(html)
        return out
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.monotonic() - start) * 1000)
        return RenderResponse(
            status=599,
            final_url=req.url,
            elapsed_ms=elapsed,
            fetch_profile=req.fetch_profile,
            error=f"playwright_failed: {exc}",
        )
    finally:
        try:
            await page.close()
        except Exception:  # noqa: BLE001
            pass
        if ephemeral_ctx is not None:
            try:
                await ephemeral_ctx.close()
            except Exception:  # noqa: BLE001
                pass
        elif req.persistent:
            await _save_context_state(domain, ctx)


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok",
        "playwright_ready": _chromium is not None,
        "stealth_available": STEALTH_AVAILABLE,
        "active_persistent_contexts": list(_contexts.keys()),
        "profiles_dir": str(PROFILES_DIR),
        "vpn_proxy": _vpn_proxy_kwargs() or None,
    }


async def _fetch_flaresolverr(req: RenderRequest) -> RenderResponse:
    """Cloudflare jschl bypass через FlareSolverr.

    * Используется при детекте `cf-ray`, `cf_chl_jschl_tk`, 403 от Cloudflare.
    * Возвращает HTML после прохождения challenge + cookies для сохранения
      в persistent context.
    """
    from flaresolverr_client import flaresolverr_request

    start = time.monotonic()
    flare = await flaresolverr_request(req.url, timeout_s=req.timeout_s)
    elapsed = int((time.monotonic() - start) * 1000)
    if not flare.ok:
        return RenderResponse(
            status=flare.status,
            final_url=flare.final_url,
            elapsed_ms=elapsed,
            fetch_profile="flaresolverr",
            error=flare.error,
        )
    title = _extract_title(flare.html)
    out = RenderResponse(
        status=flare.status,
        final_url=flare.final_url,
        elapsed_ms=elapsed,
        fetch_profile="flaresolverr",
        title=title,
    )
    if req.mode == "html":
        out.html = flare.html
    elif req.mode == "markdown":
        out.markdown = _to_markdown(flare.html)
    else:
        out.text = _to_text(flare.html)
    # ! Persistent context per-domain получает cookies от FlareSolverr —
    # ! следующий заход через playwright_stealth уйдёт без challenge.
    if req.persistent and _chromium is not None and flare.cookies:
        try:
            domain = _domain(req.url)
            ctx = await _get_or_create_context(domain, persistent=True)
            await ctx.add_cookies(
                [
                    {
                        "name": c.get("name"),
                        "value": c.get("value"),
                        "domain": c.get("domain") or domain,
                        "path": c.get("path", "/"),
                        "secure": bool(c.get("secure")),
                        "httpOnly": bool(c.get("httpOnly")),
                    }
                    for c in flare.cookies
                    if c.get("name") and c.get("value")
                ]
            )
            await _save_context_state(domain, ctx)
        except Exception:  # noqa: BLE001
            pass
    return out


@app.post("/render", response_model=RenderResponse)
async def render(req: RenderRequest) -> RenderResponse:
    if req.fetch_profile == "static_http":
        return await _fetch_static_http(req)
    if req.fetch_profile == "flaresolverr":
        return await _fetch_flaresolverr(req)
    return await _fetch_playwright(req)


@app.post("/clear-context")
async def clear_context(domain: str) -> dict[str, Any]:
    """Сбросить persistent state конкретного домена (для отладки)."""
    state_path = PROFILES_DIR / f"{domain}.state.json"
    removed = False
    if state_path.exists():
        state_path.unlink()
        removed = True
    async with _context_lock:
        ctx = _contexts.pop(domain, None)
        if ctx is not None:
            await ctx.close()
    return {"domain": domain, "removed_state": removed, "context_dropped": ctx is not None}
