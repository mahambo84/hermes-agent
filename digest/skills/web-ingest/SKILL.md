---
id: web-ingest
name: Web Ingest
version: 1.0
inputs:
  - url: string (required)
  - mode: html | text | markdown (default markdown)
  - fetch_profile: auto | static_http | playwright_local | playwright_stealth | playwright_stealth_geo | flaresolverr
  - simulate_human: bool (default true)
  - persistent: bool (default true)
  - geo_profile: ru_ru | de_eu | us_west | me (optional, требует VPN)
outputs:
  - normalized text/markdown с метаданными (title, status, elapsed_ms)
required_tools:
  - web (web_render)
  - vpn (vpn_switch — опционально)
required_services:
  - services/web_render :8090
  - flaresolverr :8191 (опционально, для cloudflare)
---

# Skill: Web Ingest

Универсальный ingest-механизм: получить любую URL, пройти anti-bot,
вернуть нормализованный текст/markdown. Используется и для дайджеста,
и для тематических сводок, и для ad-hoc запросов агента в чат.

## Когда использовать

* Сайт отдаёт пустой HTML по статике → `playwright_stealth`.
* Cloudflare 403 / `cf-ray` → `flaresolverr`.
* Geo-block (Reuters, BBC) → `playwright_stealth_geo` + предварительный
  `vpn_controller.py connect --profile de_eu`.
* Статика без JS — `static_http` (быстрее).
* Не уверены — `auto` (статика, при пустоте → playwright → flaresolverr).

## Как агент использует

```python
result = web_render(
    url="https://www.reuters.com/world/europe/...",
    mode="markdown",
    fetch_profile="playwright_stealth_geo",
    geo_profile="de_eu",
    simulate_human=True,
)
```

## Persistent context

Каждый домен накапливает cookies в `services/web_render/profiles/<domain>/`.
При следующем заходе acceptance cookie-баннеров уже не показывается.

## Сброс состояния

```bash
curl -X POST http://127.0.0.1:8090/clear-context \
     -H 'Content-Type: application/json' \
     -d '{"domain": "reuters.com"}'
```

## Метрики

`elapsed_ms` < 3000 для статики, < 8000 для playwright_stealth, < 30000 для
flaresolverr. При деградации >50% запросов — расширить пул UA или увеличить
`timeout_s`.
