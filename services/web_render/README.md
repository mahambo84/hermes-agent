# Hermes web_render service

Локальный микросервис на FastAPI + Playwright для рендеринга веб-страниц
(JS-heavy, anti-bot, geo-blocked) и публикации в Hermes как обычный
HTTP-эндпоинт. Заменяет внешние зависимости (Jina AI, BrowserBase) на
локальную инфраструктуру.

## Эндпоинты

```
GET  /healthz                    — liveness / browser status
POST /render                     — рендер URL
POST /clear-context              — сброс persistent context per-domain
```

### POST /render

Тело:

```json
{
  "url": "https://example.com/article",
  "fetch_profile": "auto",
  "mode": "markdown",
  "wait_for_selector": "article",
  "simulate_human": true,
  "persistent": true,
  "geo_profile": "eu_de",
  "timeout_s": 20
}
```

`fetch_profile`:

- `static_http` — простой `httpx` (RSS, чистые JSON API)
- `playwright_local` — Chromium без stealth
- `playwright_stealth` — stealth + persistent cookies (агрегаторы, SPA)
- `playwright_stealth_geo` — stealth + WireGuard + persistent
- `auto` — выбирает на лету: static→playwright при пустом/JS-only HTML

`mode`: `markdown` (default), `html`, `text`, `screenshot`.

Ответ:

```json
{
  "url": "...",
  "status": 200,
  "html": "...",
  "text": "...",
  "markdown": "...",
  "title": "...",
  "metadata": {"profile": "playwright_stealth", "elapsed_ms": 1820}
}
```

## Запуск

```bash
cd /home/maksim/.hermes/services/web_render
./venv/bin/uvicorn app:app --host 127.0.0.1 --port 8090
```

или через systemd:

```bash
systemctl --user start hermes-web-render.service
systemctl --user status hermes-web-render.service
journalctl --user -u hermes-web-render.service -f
```

Healthcheck:

```bash
curl -s http://127.0.0.1:8090/healthz
```

## Persistent context per-domain

Для каждого `eTLD+1` хранится профиль в `services/web_render/profiles/<domain>/`
(cookies, localStorage, IndexedDB, кэш). Обеспечивает:

- сохранение acceptance cookie-баннеров между запусками,
- стабильную fingerprint для anti-bot heuristics,
- быстрый повторный заход без redirect-цепочек.

Сбросить состояние:

```bash
curl -s -X POST http://127.0.0.1:8090/clear-context \
     -H 'Content-Type: application/json' \
     -d '{"domain": "reuters.com"}'
```

## Эмуляция человеческого поведения (`simulate_human=true`)

- `navigator.webdriver` маскируется (через `playwright-stealth`).
- Случайные паузы 80–250 мс между шагами.
- Плавные скроллы `mouse.wheel` для lazy-load.
- Микро-движения мыши перед кликом.
- Авто-acceptance cookie-баннеров по DSL `button:has-text("Принять")` /
  `button:has-text("Accept")` / `[data-testid="cookie-accept"]`.

## Hermes-tool

Зарегистрирован в `hermes-agent/tools/web_render.py` как `web_render` в
toolset `web`. Параметры идентичны `/render` endpoint.

## Troubleshooting

| Симптом | Решение |
|---|---|
| `503 Browser not ready` на `/healthz` | Перезапустить service; проверить `playwright install chromium`. |
| `TimeoutError: page.goto` | Увеличить `timeout_s`; сменить `fetch_profile` на `playwright_stealth`. |
| Cloudflare 403 | Перейти на `flaresolverr` профиль (этап I2, в работе). |
| Geo-block 451/403 | Указать `geo_profile`; `vpn_controller.py connect --profile <p>`. |
| Утечка памяти | Перезапуск через systemd по таймеру (ежесуточно). |

## Безопасность

- Слушает только `127.0.0.1` (локально).
- Не принимает `file://`/`data://` (фильтрация в `_validate_url`).
- HTTP-таймаут жёстко ограничен 60 c.
- Persistent context per-domain — секрет уровня cookie-jar; `chmod 700` на
  `profiles/`.
