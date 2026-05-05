# Hermes — карта возможностей агента (J1)

Составляется по факту: какие skills/tools реально присутствуют и в какие
toolset'ы зарегистрированы. Используется агентом при холодном старте, чтобы
выбрать корректный набор инструментов под задачу.

## Skills

| Skill | Путь | Назначение |
|---|---|---|
| `military-digest` | `digest/skills/military-digest/SKILL.md` | Утренние/вечерние ВПС-сводки |
| `web-ingest` | `digest/skills/web-ingest/SKILL.md` | Получить и обработать веб-страницу через `web_render` |
| `source-audit` | `digest/skills/source-audit/SKILL.md` | Прогон `source_health_check.py`, доклад в Telegram |
| `mtproto-fetch` | `digest/skills/mtproto-fetch/SKILL.md` | Ad-hoc запросы к Telegram через MTProto |
| `topic-brief` | `digest/skills/topic-brief/SKILL.md` | Тематические сводки по запросу |

Скилы из `hermes-agent/optional-skills/` (research, security, devops, ...) — общая база, не относится напрямую к digest-конвейеру, но подгружается через registry.

## Tools (Hermes-registered)

| Tool | Toolset | Источник | Что делает |
|---|---|---|---|
| `web_render` | `web` | `hermes-agent/tools/web_render.py` | Локальный Playwright-рендер JS/anti-bot/geo-blocked страниц (proxy-aware при активном XRay) |
| `mtproto_fetch` | `web` | `hermes-agent/tools/web_render.py` | Telegram MTProto через Pyrogram |
| `vector_search` | `digest` | `hermes-agent/tools/digest_tools.py` | DuckDB semantic search по свежим новостям |
| `source_register` | `digest` | `hermes-agent/tools/digest_tools.py` | Добавление источника в sources.yaml с валидацией |
| `topic_brief_run` | `digest` | `hermes-agent/tools/digest_tools.py` | Синхронный запуск topic-brief |
| `vpn_switch` | `digest` | `hermes-agent/tools/digest_tools.py` | Amnezia VPN: XRay primary + AmneziaWG 2.0 fallback (`prefer=auto`) |
| `web_search` | `browser` | core | Поиск URL по запросу |
| `browser_*` | `browser` | core | (отключены через `browserbase.enabled: false`) |
| `cronjob` | `cronjob` | core | CRUD cron-задач |
| `send_message` | `messaging` | core | Кросс-платформенное сообщение |
| `mixture_of_agents` | `moa` | core | Reasoning ensemble |
| `skills_*` | `skills` | core | CRUD скилов |
| `honcho_*` | (memory plugin) | `plugins/memory/honcho` | Память L4: profile/search/reasoning/context/conclude |

## Локальные сервисы (хосты)

| Сервис | Порт | Назначение | Юнит |
|---|---|---|---|
| `hermes-web-render` | 8090 | Playwright/stealth render с persistent context, cookie-acceptance, FlareSolverr-fallback | `hermes-web-render.service` |
| `hermes-flaresolverr` | 8191 | Cloudflare jschl bypass | `hermes-flaresolverr.service` |
| `hermes-embedding-proxy` | 8092 | Honcho embeddings (LMStudio Qwen3-Emb-4B → OpenRouter fallback, trim 2560→1536 + L2-norm) | `hermes-embedding-proxy.service` |
| Honcho API | 8000 | L4-память (FastAPI) | `~/honcho/docker-compose.yml` |
| Honcho deriver | (no port) | LLM-обработка очереди | `~/honcho/docker-compose.yml` |
| LMStudio | 1234 | LLM (qwen3.5-9b) + embeddings (Qwen3-Embedding-4B) | внешний (192.168.2.107) |

## Принципы выбора toolset'а

| Сценарий | Toolset(ы) |
|---|---|
| Cron-дайджест | `web`, `cronjob`, `messaging`, memory plugin |
| /topic_brief | `web`, `messaging`, memory plugin |
| Source-audit | `web`, `cronjob` |
| Чат-режим | `web`, `browser` (без BrowserBase), `skills`, memory plugin |

## Гарантии и preconditions

* `web_render` требует, чтобы `hermes-web-render.service` был активен — `systemctl --user is-active hermes-web-render.service`.
* `mtproto_fetch` требует валидной `tg_sessions/digest_user.session` — иначе `availability_reason()` вернёт причину.
* `honcho_*` требует, чтобы Honcho-стек слушал `localhost:8000` и embedding-proxy на `127.0.0.1:8092` (для записи новых сообщений).
* `cronjob` использует `~/.hermes/cron/` — должен быть writable.
* `vpn_switch` требует профилей в `digest/vpn_profiles/index.json` (наполняется через `extract_amnezia_profiles.py`).
* Холодный старт агента: запустить `digest/scripts/agent_capability_audit.py` — он проверит все 9 capability и выдаст JSON-карту в `runtime/agent_capability_report.json`.

## Связь со skills

Скил `military-digest` **должен** иметь доступ к `web` (для рендера агрегаторов) и `cronjob` (для само-планирования). Скил `topic-brief` — то же плюс возможность вызывать вспомогательные субагенты через delegation. Любой из этих скилов читает `digest/AGENTS.md` для оперативных инструкций.
