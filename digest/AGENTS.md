# digest/AGENTS.md — оперативные инструкции агента для конвейера дайджеста

Этот файл — карманное руководство для агента (Hermes/делегата) при работе
с digest-конвейером. Цель — детерминированные ответы на типовые ситуации.

**Шапка, абзацы по регионам, имена, атрибуция без @-каналов, конкретика фактов и выводов** — единый источник правды в [`/home/maksim/.hermes/digest_style_rules.yaml`](/home/maksim/.hermes/digest_style_rules.yaml) (блоки `header_and_time_policy`, `paragraph_and_region_policy`, `naming_policy`, `source_attribution_in_body_policy`, `rf_interest_closing_policy` и др.); навык [`military-digest`](/home/maksim/.hermes/skills/workflows/military-digest/SKILL.md) и промпт [`digest/prompts/military_digest_prompt.txt`](/home/maksim/.hermes/digest/prompts/military_digest_prompt.txt) должны с ним совпадать.

## 1. Когда какой fetch_profile использовать

| Ситуация | fetch_profile | примечание |
|---|---|---|
| Чистый RSS / JSON API | `static_http` | быстро, без anti-bot |
| Обычный сайт без anti-bot | `playwright_local` | без stealth-плагина |
| Агрегаторы / SPA / news-сайты | `playwright_stealth` (default) | persistent context |
| Geo-blocked (Reuters, BBC) | `playwright_stealth_geo` | + `vpn_switch(profile=..., prefer="auto")` ДО запроса |
| Cloudflare 403/`cf-ray` | `flaresolverr` | автоматически на retry в `fetch_with_render` |
| Telegram open/closed | `mtproto` (Pyrogram) | fallback `t.me/s/` через `playwright_stealth` |
| Не уверены | `auto` | статика → playwright → flaresolverr |

## 2. Когда тригерить Amnezia VPN

**Политика хоста (по умолчанию):** `HERMES_VPN_MANUAL_ONLY=1` — оператор **всегда**
включает Amnezia VPN в GUI вручную. Hermes только **регистрирует** GUI
(`connect --prefer external`), **не** поднимает self-managed xray/awg в cron/collect.

Hermes использует Amnezia VPN с тремя backend-ами (порядок auto-цепочки, если manual-only выключен):

1. **`external_amnezia_gui`** — если на машине **уже запущен** AmneziaVPN
   GUI и держит SOCKS5 на `127.0.0.1:10808`, агент использует его как
   готовый прокси (pass-through). Hermes собственный xray НЕ запускает.
2. **`xray` (self-managed)** — если GUI закрыт, Hermes сам поднимает
   `xray-core` с тем же inbound. Низкоуровневый proxy SOCKS5/HTTP на
   `127.0.0.1:10808/10809`.
3. **`awg` (fallback)** — если оба XRay-пути не дали зелёный probe,
   AmneziaWG 2.0 (полноценный TUN-туннель ОС с маркерами Jc/Jmin/S1/S2).

WireGuard (классический wg-quick) больше не используется.

Агент **должен** запустить `vpn_switch(profile="<slug>", prefer="auto")`
ПЕРЕД сбором, если:
* В каталоге `geo_profile` источника не пустой.
* Source-health отметил его как `vpn_first`.
* Агент видит `latency_ms > 30000` и `error_class: timeout` на ранее
  работающем источнике (часто — гео-блокировка).

`prefer="auto"` (default) идёт по цепочке `external_amnezia_gui → xray →
awg`. Принудительно зафиксировать backend:
* `prefer="external"` — только GUI, не запускать свой xray (полезно
  если пользователь явно поднял VPN через GUI).
* `prefer="xray"` — только self-managed xray (потребует чтобы GUI был
  выключен; иначе порт 10808 занят).
* `prefer="awg"` — пропустить XRay-цепочку и сразу AmneziaWG 2.0.
  Используй когда в `runtime/xray_<slug>.log` видны срывы handshake
  (DPI глушит XRay; AmneziaWG 2.0 с обфускацией справляется).

При активном XRay контроллер пишет `runtime/vpn_proxy.json` —
`web_render` и `collect_sources` автоматически проксируют исходящий
трафик через локальный HTTP-прокси на 127.0.0.1:10809. Никаких
дополнительных env-переменных агент устанавливать не должен.

После сбора группы — `vpn_switch(profile=..., action="disconnect")`.
Контроллер глушит и xray-процесс, и AWG-туннель.

Список доступных профилей: `vpn_switch(action="list-profiles")` или
`cat digest/vpn_profiles/index.json`. Если index пустой — пользователь
ещё не сделал manual import (см. RUNBOOK_VPN_AMNEZIA.md).

## 3. FloodWait в MTProto

* Pyrogram сам уйдёт в backoff (60–300с). НЕ инициализировать клиент
  заново — это убьёт session.
* При >5 подряд FloodWait — переключиться на `t.me/s/` через `web_render`
  (graceful degradation).

## 4. Какой LLM-провайдер для какой стадии

| Стадия | Primary | Fallback |
|---|---|---|
| Lead sentence (быстрая) | LMStudio | GigaChat |
| Assessment (батчевый) | LMStudio | OpenRouter |
| Translate (Arabic→Russian) | LMStudio (qwen3.5) | OpenRouter |
| Editorial gate (без LLM) | — | — |
| Topic-brief multi-perspective | LMStudio | GigaChat |

Circuit breaker: 3 подряд провала primary → 10 минут пропуск → fallback.
Тип провала фиксируется в `runtime/model_circuit_state.json`.

## 5. Частичная доступность источников

* Источники считаются равнозначными по доверию; нет блокировки выпуска по доле «ok» в coverage или по классу C1.
* При сбоях отдельных лент всё равно собирайте максимум доступного материала; при необходимости укажите в тексте сводки, какие блоки данных неполные (без режима KPI-деградации).

## 6. Как трактовать ответ `editorial_gate.py`

* `approved: true` → можно публиковать.
* `approved: false` — смотреть `blockers` (стиль из YAML, субъектная разметка, цитаты/атрибуция).
* `warnings` — справочно, не блокирует.

**Примечание:** Проверка привязки к интересам РФ ОТКЛЮЧЕНА (строки 45-48 закомментированы). Теперь фильтр принимает все новости независимо от их связи с интересами РФ.

## 7. Cold-start checklist (при создании свежей сессии)

```bash
# 1. Сервисы
systemctl --user is-active hermes-web-render.service
docker compose -f ~/honcho/docker-compose.yml ps | grep running
docker compose -f ~/flaresolverr/docker-compose.yml ps | grep running

# 2. MTProto-сессия
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session

# 3. LLM
curl -sf http://192.168.2.107:1234/v1/models > /dev/null

# 4. Honcho API
curl -sf http://localhost:8000/openapi.json > /dev/null

# 5. KPI snapshot
hermes-agent/venv/bin/python digest/scripts/kpi_report.py --days 7 | jq .acceptance_snapshot
```

## 8. Шаблон ответа на «дайджест не пришёл»

```
Проверяю доставку. Текущая матрица:
- Последний digest job: <name> @ <last_run_at>
- last_status: <ok/fail>
- last_delivery_error: <text or null>

Шаги диагностики:
1. email_failure_matrix.py за 7 дней
2. email_repro.py — на 3 адреса
3. Сравнение: mail.ru fail / Gmail success → spam-filter; везде fail → канал.

Если outbox/pending непустой — drain в работе, ожидайте 5 минут.
```

## 9. Точки входа и паритет с cron

| Сценарий | Команда / скрипт | Примечание |
|---|---|---|
| Он-деманд «как Hermes-cron» (сбор + оркестратор + assemble + опц. редакция) | `python3 /home/maksim/.hermes/scripts/digest_collect_sources.py` | Выставляет `DIGEST_PIPELINE_BACKEND` по умолчанию `hermes_delegate`; при `DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1` после assemble вызывается `digest/scripts/editorial_chain.py`. |
| Системный email-cron | `/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh daily\|weekly` | Внутри `run_digest_pipeline.py`: оркестратор **включён по умолчанию**; `DIGEST_ENABLE_MULTI_AGENT=0` → `--no-multi-agent-pipeline`. |
| Ручной email-пайплайн | `python3 .../digest/scripts/run_digest_pipeline.py --mode daily` | Явно `--no-multi-agent-pipeline` только если нужен старый путь без оркестратора. |
| Делегирование в отдельных `HERMES_HOME` (infocollector / infoanalyst / infovalidator + критик) | env `DIGEST_DELEGATE_PROFILE_HOMES=1` | Таймаут: `DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC` (сек). При сбое subprocess — откат на in-process `delegate_task`. |
| Опциональная отправка текста в Telegram после ручного прогона | `python3 /home/maksim/.hermes/digest/scripts/digest_telegram_send.py --file ...` | Токен и chat id только из env (`DIGEST_TELEGRAM_BOT_TOKEN`, `DIGEST_TELEGRAM_CHAT_ID`). |

Источник правды по операциям в чате и crontab: [`digest/operational_commands.md`](/home/maksim/.hermes/digest/operational_commands.md).

## 10. Нельзя

* Запускать BrowserBase tool/transport — выключен в `config.yaml::browserbase.enabled: false`.
* Игнорировать жёсткие blockers из `editorial_gate` (стиль, разметка, атрибуция), если они есть.
* Логировать тело session-файла Pyrogram или storage_state web_render.
* Публиковать в чат `EMAIL_ALLOWED_USERS` без проверки.
