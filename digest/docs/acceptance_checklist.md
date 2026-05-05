# Hermes digest overhaul — acceptance checklist

Контрольный список приёмки реформы конвейера дайджеста.
Все пункты — про **наблюдаемое поведение системы**, не про артефакты в коде.

## A. Стабилизация конвейера

- [x] `digest/sources.yaml` нормализован: единый `source_catalog` (плоский), удалены legacy-блоки `sources.rss/websites/telegram_open_channels/source_catalog_merged`.
- [x] `metadata.total_sources`/`by_class`/`by_type` совпадают с фактическим содержимым каталога (см. smoke-тест `test_collect_sources_smoke.py::SourcesYamlIntegrityTests`).
- [x] `source_roles` ссылаются только на существующие id источников.
- [x] Regex `tgme_widget_message\b` в `extract_telegram_items_count` корректно матчит class-атрибут (smoke-тест `TelegramRegexTests`).
- [x] `build_source_inventory` агрегирует все группы каталога (rss, websites, telegram_open_channels, telegram_closed_channels, manual_intake).
- [x] Удалены 8 осиротевших скриптов `telegram_web_*`/`telegram_web_parser_*`/`military_digest_web.py`/`parse_sources_yaml.py`.

## B. Self-hosted Honcho

- [x] Контейнеры `honcho-api`, `honcho-deriver`, `honcho-postgres`, `honcho-redis` запущены через docker compose.
- [x] `curl -s http://localhost:8000/openapi.json | head -c 200` отдаёт JSON.
- [x] Embeddings провайдер: OpenRouter `text-embedding-3-small` (1536 dim — требование pgvector).
- [x] LLM провайдер: LMStudio `qwen/qwen3.5-9b` через `vllm`-совместимый шлюз.
- [x] `~/.honcho/config.json` указывает на локальный Honcho; в `config.yaml` `memory.provider: honcho`.
- [x] `HonchoMemoryProvider.is_available()` возвращает `true` в Hermes runtime.
- [x] Скрипт `digest/scripts/honcho_observations.py --dry-run` формирует валидный payload.
- [x] Реальный push в Honcho через тот же скрипт записывает messages в session `digest-source-observations`.

## C. Telegram MTProto

- [x] `.env`: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_PHONE`, `TELEGRAM_SESSION_DIR` присутствуют.
- [x] `digest/scripts/telegram_mtproto_client.py` экспортирует `TelegramMTProtoClient` с методами `is_available`, `availability_reason`, `get_recent_posts`, `resolve_handle`, `get_chat_meta`.
- [x] `digest/scripts/telegram_mtproto_login.py` — интерактивный CLI; пользователь выполняет один раз, после чего `tg_sessions/digest_user.session` появляется на диске.
- [x] `collect_sources.py::collect_telegram_snapshot` использует MTProto в первом приоритете, при недоступности — fallback на `t.me/s/{handle}`.
- [x] При `USERNAME_INVALID` MTProto-клиент пишет рекомендацию в `runtime/handle_corrections.log` для последующего ревью.
- [ ] *Manual:* пользователь выполняет SMS-логин под телефоном `+79266004314` (одноразово).

## D. Web render service

- [x] `services/web_render/` развёрнут с собственным `venv`; зависимости — `playwright==1.x`, `playwright-stealth==2.0.3`, `fastapi`, `uvicorn`, `httpx`, `beautifulsoup4`, `pydantic`.
- [x] systemd user-unit `hermes-web-render.service` слушает `127.0.0.1:8090`, рестарт on-failure, lifespan управляет Chromium.
- [x] Endpoint `/healthz` возвращает 200 OK; `/render` отрабатывает оба режима (`static_http`, `playwright`).
- [x] Persistent context per-domain — состояние сохраняется в `services/web_render/profiles/<domain>/`.
- [x] `_simulate_human` маскирует `navigator.webdriver` и эмулирует поведение (паузы, scroll, mouse moves) при `simulate_human=true`.
- [x] Hermes-tool `web_render` зарегистрирован в `tools/web_render.py`, toolset `web`.
- [x] `collect_sources.py::fetch_with_render` — статика-первая стратегия с авто-fallback на Playwright при пустом/JS-only/Cloudflare-маркированном HTML.

## E. Покрытие источников и VPN

- [x] `digest/scripts/source_health_check.py` опрашивает каждый источник через профиль типа и формирует `runtime/source_health_latest.{json,md}` с разбивкой `ok / handle_resolve / vpn_first / retry_with_render / disable_or_replace`.
- [x] `digest/scripts/apply_source_health_routing.py` применяет рекомендации в `sources.yaml` (правка `telegram_handle`/`url`, `fetch_profile`, `enabled: false`); поддержан `--dry-run` и автоматический бэкап.
- [x] `digest/scripts/vpn_controller.py` поддерживает CLI: `list-profiles`, `connect --profile`, `switch --profile`, `disconnect`. Профили хранятся в `digest/vpn_profiles/`.
- [ ] *Manual:* пользователь кладёт WireGuard `.conf` файлы в `digest/vpn_profiles/` и настраивает `sudoers` для `wg-quick` (см. `digest/vpn_profiles/README.md`).

## F. Качество и эффективность субагент-конвейера

- [x] `config.yaml::digest_pipeline.model_dispatcher.provider_priority` и `scripts/model_dispatcher.py::PROVIDERS` совпадают: `custom:lmstudio` → `GigaChat` → `OpenRouter`.
- [x] Circuit breaker: 3 подряд провала primary → 10-минутный bypass; отражено в `failover.circuit_open_minutes`.
- [x] `digest/scripts/assess_news_batched.py` распределяет items по батчам (по 10), параллельно обрабатывает их через `ThreadPoolExecutor` (max 3), пишет `news_assessments_latest.json`.
- [x] `editorial_gate.py` блокирует публикацию при `coverage<60%` (`COVERAGE_BLOCK_THRESHOLD=0.6`) и при отсутствии C1-источников у любого news-item.
- [x] `kpi_report.py --alert` отправляет Telegram-алерт при 2+ подряд degraded прогонов; anti-spam — 6 часов.
- [x] `honcho_observations.py` вызывается после KPI-job (через wrapper `scripts/digest_kpi_report.py`), пишет наблюдения в Honcho.

## G. Документация и pytest

- [x] `digest/docs/acceptance_checklist.md` (этот файл).
- [x] `digest/docs/RUNBOOK_TELEGRAM_MTPROTO.md` — операционный runbook MTProto.
- [x] `digest/docs/RUNBOOK_HONCHO.md` — операционный runbook Honcho.
- [x] `services/web_render/README.md` — описание сервиса, эндпоинты, профили, troubleshooting.
- [x] pytest-набор: `tests/test_collect_sources_smoke.py`, `tests/test_editorial_gate_extended.py`, `tests/test_kpi_report_alerting.py`, `tests/test_honcho_observations.py` — все зелёные через `pytest digest/tests/`.

## Запуск приёмки

```bash
cd /home/maksim/.hermes
hermes-agent/venv/bin/python -m pytest digest/tests/ -q
hermes-agent/venv/bin/python digest/scripts/source_health_check.py
hermes-agent/venv/bin/python digest/scripts/honcho_observations.py --dry-run
hermes-agent/venv/bin/python digest/scripts/kpi_report.py --days 7
curl -s http://localhost:8090/healthz
curl -s http://localhost:8000/openapi.json | head -c 200
```
