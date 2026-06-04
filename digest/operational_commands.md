# Операционные команды дайджеста

Ниже команды для Telegram/Email-чата с Hermes.

## Запуск сводки по требованию

В Telegram (чат Hermes):

- `/digest` — сводка с окном по умолчанию (как в конфигурации дайджеста / `.env`).
- `/digest 72` — только события за последние **72 часа** (агент по навыку `military-digest` выставляет `HERMES_DIGEST_WINDOW_HOURS` и запускает канонический скрипт; см. [SKILL.md](/home/maksim/.hermes/skills/workflows/military-digest/SKILL.md)).
- `/digest weekly` — недельный профиль (`HERMES_DIGEST_MODE=weekly` + тот же скрипт — через инструкции в SKILL).
- Устаревшие алиасы: `/digest-now`, то же без аргументов.

**Технически:** в [`config.yaml`](/home/maksim/.hermes/config.yaml) заданы `quick_commands` с `type: alias` на **`/military-digest`** (ключи `digest`, `digest-now`). Slash-аргументы не подставляются в окружение gateway автоматически — ими руководит модель по контракту SKILL. В выпадающем меню Telegram по-прежнему может отображаться **`/military_digest`** (из навыков); **`/digest`** набирают вручную или из истории. После правки `config.yaml` нужен **перезапуск gateway** (или процесс, перечитавший конфиг).

Эквивалент через общий cron UI (без выбора окна на лету): `/cron run f9218185064a` — задача `Military Digest OnDemand`, доставка как у задачи (`telegram`, email при настройке).

## Тематическая сводка / реакция на событие (topic-brief)

В Telegram (чат Hermes):

- `/topic_brief <событие>` — полный сбор по каталогу источников и текст **«Международная реакция на событие: …»** (режим `depth=full`, окно по умолчанию 72 ч).
- `/topic_brief_full <событие>` — то же (явный alias).
- Флаги в строке команды: `--window 48h`, `--depth normal|full`, `--focus middle_east` (парсер: [`topic_brief_command_parser.py`](/home/maksim/.hermes/digest/scripts/topic_brief_command_parser.py)).

**Технически:** агент по навыку [`topic-brief`](/home/maksim/.hermes/skills/workflows/topic-brief/SKILL.md) запускает:

```bash
python3 /home/maksim/.hermes/digest/scripts/topic_brief_run.py --depth full --topic "..." --time-window 72h
```

Ожидаемое время полного прогона: **30–90 минут** (весь каталог RSS/websites/Telegram/X). Артефакты: `digest/runtime/topic_brief/<slug>/<run_id>/reaction.md`.

Dry-run (без сбора): `--dry-run`.

## Плановые выпуски

- `Military Digest 05:30` — автоматически в 05:30 (окно ingest **12 ч**)
- `Military Digest 17:30` — автоматически в 17:30 (окно ingest **12 ч**)
- `Military Digest Weekly 7.00` — автоматически в понедельник 07:00 (Hermes-cron; почта — тот же текст, что в Telegram, если в задаче указан `deliver` с `email`)

### Два контура доставки (куда «приходит» дайджест)

1. **Планировщик Hermes** ([`cron/jobs.json`](/home/maksim/.hermes/cron/jobs.json)): поле `deliver` у задач (например `telegram,email:hramof@mail.ru`) — доставка через агента после прогона skill **military-digest**. Результаты сохраняются в `cron/output/<job_id>/`. Это основной канал «чат Hermes / Telegram + указанный email».

2. **Системный cron** на машине пользователя: [`digest/scripts/run_digest_pipeline.sh`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh) (`daily` / `weekly`). По умолчанию те же слоты, что у Hermes (утро/вечер и пн 07:00 МСК при `TZ=Europe/Moscow`), но письмо — **другой конвейер** (`run_digest_pipeline.py` + outbox). На эталонном хосте **плановые** строки `daily` и `weekly` в `crontab` отключены (закомментированы), чтобы почта шла только из Hermes-cron вместе с Telegram (паритет текста). Ручной прогон скрипта по-прежнему возможен. Переменные SMTP: `GMAIL_EMAIL`, `GMAIL_APP_PASSWORD`, опционально `EMAIL_PRIMARY_RECIPIENT`. Флаг `--recipients` в [`run_digest_pipeline.py`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py) переопределяет список.

Если «не пришло утром», проверьте Hermes/Telegram и доставку из [`cron/jobs.json`](/home/maksim/.hermes/cron/jobs.json); отдельно — `email_outbox/pending/` только если снова включите системный email-cron или ручную отправку outbox, см. [`digest/SMTP_DELIVERY_RUNBOOK.md`](/home/maksim/.hermes/digest/SMTP_DELIVERY_RUNBOOK.md).

### Независимые каналы Telegram и email (Hermes-cron)

Если в `deliver` задачи указаны **и** `telegram`, **и** `email:...`, планировщик отправляет **два отдельных прохода**:

1. Все Telegram-цели (личный чат + канал `-100…`) — полная цепочка региональных сообщений.
2. Все email-цели — тот же текст, без влияния на Telegram.

Сбой SMTP (**email**) не обрывает цепочку в Telegram. В `last_delivery_error` может остаться предупреждение вида `email: delivery error: …`, при этом `last_status` остаётся `ok`, если Telegram доставлен.

Реализация: [`hermes-agent/cron/scheduler.py`](/home/maksim/.hermes/hermes-agent/cron/scheduler.py) (`_deliver_independent_channels`), дайджест — [`hermes-agent/cron/digest_publish.py`](/home/maksim/.hermes/hermes-agent/cron/digest_publish.py).

### Переобработка артефакта v6 (без collect)

```bash
DIGEST_HEADER_AS_OF_UTC=2026-05-24T03:06:42+00:00 \
  python3 /home/maksim/.hermes/digest/scripts/reprocess_digest_blocks_v5.py
python3 /home/maksim/.hermes/scripts/digest_telegram_publish_direct.py
# повторная отправка того же выпуска после правок:
python3 /home/maksim/.hermes/scripts/digest_telegram_publish_direct.py --force
```

Правила **v6** (`composition_rules_version: v6` в артефакте) применяются автоматически при каждом `digest_blocks_assembly.py` и в `finalize_blocks_payload`: лексика (В.Зеленский, Д.Трамп, млн., с.г.), RF-рамка блока «Украина», мостики «На этом фоне…», порядок БВ (Иран → Ливан), содержательное заключение РФ, дедуп запевки. YAML: [`digest_style_rules.yaml`](/home/maksim/.hermes/digest_style_rules.yaml) (`ukraine_line_editorial_policy`, `block_composition_policy`). Код: [`digest_content_quality.py`](/home/maksim/.hermes/digest/scripts/digest_content_quality.py).

### Эталонный пользовательский crontab (источник правды)

Фактическая конфигурация — вывод `crontab -l` на хосте Hermes. Ожидаемые строки (дубликаты не добавлять):

- (опционально, отключено для паритета с Hermes) `30 5 * * *` и `30 18 * * *` → `run_digest_pipeline.sh daily`
- (опционально, отключено для паритета с Hermes) `0 7 * * 1` → `run_digest_pipeline.sh weekly`
- `*/10 * * * *` → `digest/scripts/email_outbox.py drain` (ретраи SMTP для писем, поставленных в outbox вручную или сторонними задачами)

Резервные копии вида `digest/runtime/crontab_backup_*.txt` могут устареть; ориентир — живой `crontab -l`.

### Мультиагентный конвейер (по событиям evidence)

- Схема каталогов: [`digest/runtime/pipeline/README.md`](/home/maksim/.hermes/digest/runtime/pipeline/README.md).
- Ручной прогон оркестратора (после успешного `collect_sources`, иначе evidence пустой):

```bash
python3 /home/maksim/.hermes/digest/scripts/digest_pipeline_orchestrator.py --mode daily
python3 /home/maksim/.hermes/digest/scripts/digest_pipeline_orchestrator.py --resume RUN_ID
```

- Полный email-пайплайн: в [`run_digest_pipeline.py`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py) шаг оркестратора **включён по умолчанию**; для старого поведения (только collect → assemble) укажите **`--no-multi-agent-pipeline`**. Опционально: `--multi-agent-resume RUN_ID`, `--max-critique-rounds N`, `--multi-agent-limit-events K`, `--digest-pipeline-backend stub|hermes_delegate`.
- При активном оркестраторе в дочерних стадиях выставляется `HERMES_DIGEST_MULTI_AGENT=1` (для внешних скриптов при необходимости).

| Переменная | Назначение |
|------------|------------|
| `DIGEST_PIPELINE_BACKEND` | `stub` или `hermes_delegate` — программный `delegate_task` с родительским `AIAgent` ([`digest_hermes_delegation.py`](/home/maksim/.hermes/digest/scripts/digest_hermes_delegation.py)); при ошибке LM — откат на stub-стадии в оркестраторе. В обёртке [`run_digest_pipeline.sh`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh) по умолчанию пробрасывается `hermes_delegate` (переопределяется env). |
| `HERMES_DIGEST_ENABLE_EMBEDDING` | В [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py) по умолчанию **вкл.** (`!= "0"`). Обёртки [`digest_collect_sources.py`](/home/maksim/.hermes/scripts/digest_collect_sources.py) и [`digest_collect_sources_weekly.py`](/home/maksim/.hermes/scripts/digest_collect_sources_weekly.py) выставляют **`1`**, если переменная не задана; явное **`0`** отключает векторный этап. |
| `DIGEST_ENABLE_MULTI_AGENT` | В [`run_digest_pipeline.sh`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh): значение **`0`** добавляет **`--no-multi-agent-pipeline`** (оркестратор отключён). При `1` или не задано — оркестратор выполняется; `--digest-pipeline-backend` передаётся всегда. |
| `DIGEST_EDITORIAL_CHAIN_MULTI_LLM` | В обёртках [`scripts/digest_collect_sources.py`](/home/maksim/.hermes/scripts/digest_collect_sources.py) и [`scripts/digest_collect_sources_weekly.py`](/home/maksim/.hermes/scripts/digest_collect_sources_weekly.py) по умолчанию выставляется **`1`**; после `assemble_digest` запускается [`digest/scripts/editorial_chain.py`](/home/maksim/.hermes/digest/scripts/editorial_chain.py) (три LLM-вызова), если переменная **не** в `0`/`false`/`no`/`off`. Маркер в stdout: `## EDITORIAL_CHAIN_MULTI_LLM`, артефакт: `digest/runtime/editorial_chain_latest.json`. |
| `DIGEST_DELEGATE_PROFILE_HOMES` | При `1`/`true`/`yes`/`on` тройка enrich/analyze/validate и стадия **critique** выполняются в subprocess с `HERMES_HOME=profiles/<роль>` ([`delegate_profile_worker.py`](/home/maksim/.hermes/digest/scripts/delegate_profile_worker.py)); при ошибке — откат на in-process делегирование. |
| `DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC` | Таймаут секунд на один subprocess-профиль (по умолчанию 1200). |
| `DIGEST_EVENT_DELEGATE_SUBPROCESS` | `1` (по умолчанию) — author/editor/critic/analyst через `delegate_profile_worker` в изолированном процессе (убивается по таймауту); `0` — только in-process с `DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC`. |
| `DIGEST_INPROCESS_DELEGATE_TIMEOUT_SEC` | Таймаут in-process `delegate_task` (если subprocess отключён); иначе берётся `DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC`. |
| `RSS_FEED_RETRY_COUNT` | В [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py): число **дополнительных** попыток RSS при 502/503/504 (по умолчанию 2). |
| `DIGEST_DELEGATION_PARENT_TOOLSETS` | Список через запятую toolsets родителя делегирования (по умолчанию `delegation,web,file,browser,skills`). |
| `HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC` | Бюджет стадии Telegram (сек) в [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py). Профили в [`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py): `daily_full` **300**, `daily_ondemand` **240**, `weekly_full` **360**. Диагностика: `digest/runtime/telegram_collect_report_latest.json`. |
| `HERMES_DIGEST_TG_POSTS_PER_CHANNEL` | Макс. постов с одного TG-канала в evidence (по умолчанию **12** в cron-профилях). |
| `HERMES_TELEGRAM_TME_STATIC_TIMEOUT_SEC` | Таймаут HTTP для fallback `t.me/s/` (по умолчанию **9**). |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | Секреты MTProto в [`~/.hermes/.env`](/home/maksim/.hermes/.env). Подгружаются в [`digest_collect_env.apply_collect_env`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py) при старте `digest_collect_sources_*.py` (Hermes-cron иначе запускает script до `load_dotenv` в scheduler). |
| `DIGEST_COLLECT_TIMEOUT_SEC` | Желаемый потолок (сек) на subprocess `collect_sources`; фактическое значение **не ниже** max(таблица, автооценка по `HERMES_DIGEST_STAGE_BUDGET_*` и `HERMES_LLM_SELECTION_MAX_STAGE_SEC`). Ниже оценки — только с `DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1`. |
| `DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE` | `1`/`true` — разрешить `DIGEST_COLLECT_TIMEOUT_SEC` короче автооценки (отладка; риск обрыва по timeout). |
| `DIGEST_MULTI_AGENT_TIMEOUT_SEC` | Желаемый потолок (сек) на шаг `multi_agent`; фактически **не ниже** max(таблица, оценка по `events` в evidence и `DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC`). Короче оценки — только с `DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1`. Таблица по умолчанию: daily 1800 / weekly 3600. |
| `DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE` | `1`/`true` — разрешить `DIGEST_MULTI_AGENT_TIMEOUT_SEC` короче автооценки. |
| `DIGEST_TELEGRAM_BOT_TOKEN`, `DIGEST_TELEGRAM_CHAT_ID` | Для опциональной ручной отправки текста: [`digest/scripts/digest_telegram_send.py`](/home/maksim/.hermes/digest/scripts/digest_telegram_send.py). |
| `delegation.max_concurrent_children` в `config.yaml` | Должно быть ≥ 3 для одного `delegate_task` с тремя leaf-задачами на событие. |

Эмбеддинги в evidence (`vector.nearest_neighbors` в [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py)) при включённом флаге выше; оркестратор их не пересчитывает.

## Блокировка пайплайна (flock) и ускорение повторного collect

Общий lock для Hermes prerun ([`scripts/digest_collect_daily_runner.py`](/home/maksim/.hermes/scripts/digest_collect_daily_runner.py)) и email-обёртки [`run_digest_pipeline.sh`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh):

- Файл: `digest/runtime/locks/digest_pipeline_{daily|weekly}.lock`
- По умолчанию **включено**: `HERMES_DIGEST_PIPELINE_LOCK=1` (отключить: `0`/`false`)
- Второй параллельный прогон печатает `## DIGEST_PIPELINE_LOCKED` и завершается с кодом **0** (не `PIPELINE_INCOMPLETE`)
- Hermes cron при lock и **свежем** `editorial_chain_latest.json` доставляет editorial; иначе — статус `PIPELINE_LOCKED` в cron-output

**Перед ручным prerun:**

```bash
ps aux | grep -E 'digest_collect|digest_pipeline_orchestrator' | grep -v grep
ls -la /home/maksim/.hermes/digest/runtime/locks/
```

Не запускайте второй `nohup …digest_collect_sources_*.py`, пока lock занят или идёт orchestrator.

| Переменная | Назначение |
|------------|------------|
| `HERMES_INGRESS_SKIP_SEEN` | `1` — пропуск уже виденных URL **до** fulltext/LLM (по умолчанию **0**; включать после одного успешного слота) |
| `HERMES_INGRESS_SEEN_TTL_HOURS` | TTL индекса seen (по умолчанию **16**, как `DUPLICATE_WINDOW_HOURS`) |
| `HERMES_WEBSITE_PAGE_CACHE` | `1` — при неизменённом HTML listing page переиспользовать распарсенные items (`website_page_cache.json`) |
| `HERMES_LLM_SELECTION_RETRY_ON_EMPTY` | `1` (по умолчанию) — повторный delegate при `empty_decisions` с укороченным batch |
| `HERMES_DIGEST_ORCHESTRATOR_RESUME` | `1` — resume незавершённого `digest/runtime/pipeline/<run_id>/` вместо нового прогона |
| `DIGEST_PIPELINE_RESUME_RUN_ID` | Явный run_id для `--resume` (приоритет над авто-поиском) |

Метрики skip: `ingress_seen_metrics` в stdout collect, `ingress_seen` в evidence/postmortem (`degradation_postmortem.log`). Диагностика LLM selection: `digest/runtime/llm_selection_diagnostics_latest.json`.

**Resume оркестратора** (после обрыва, lock свободен):

```bash
export HERMES_DIGEST_ORCHESTRATOR_RESUME=1
python3 /home/maksim/.hermes/scripts/digest_collect_sources_1730.py
# или явно:
python3 /home/maksim/.hermes/digest/scripts/digest_pipeline_orchestrator.py --resume RUN_ID
```

## Контроль состояния

Отправьте в чат Hermes:

- `/cron list` — список задач и их статус
- `/cron status` — состояние планировщика
- `/cron run 98f607388167` — принудительный запуск вечерней сводки
- `/cron run 80e6e9a1e0ba` — принудительный запуск утренней сводки

## Пауза/возобновление задач

- `/cron pause <job_id>`
- `/cron resume <job_id>`

Примеры:

- `/cron pause f9218185064a`
- `/cron resume f9218185064a`

## Editorial chain (тройная редакция)

После `assemble_digest` cron-обёртки вызывают [`digest/scripts/editorial_chain.py`](/home/maksim/.hermes/digest/scripts/editorial_chain.py) через [`digest_editorial_runner.py`](/home/maksim/.hermes/digest/scripts/digest_editorial_runner.py) (таймаут `DIGEST_EDITORIAL_CHAIN_TIMEOUT_SEC`, по умолчанию **1800** с).

Артефакты:

- `digest/runtime/editorial_chain_latest.json` — итог (`final_text`, `status`, `stages`)
- `digest/runtime/editorial_chain_debug_latest.json` — превью ответов этапов (author через профиль **infobrief**)
- `digest/runtime/editorial_chain_last_run.json` — rc, stderr tail, timeout последнего subprocess

Ручная проверка:

```bash
python3 /home/maksim/.hermes/digest/scripts/digest_editorial_diagnostics.py
python3 /home/maksim/.hermes/digest/scripts/editorial_chain.py
jq '{status, stages, len: (.final_text|length)}' /home/maksim/.hermes/digest/runtime/editorial_chain_latest.json
```

Приёмка ingest rollout включает блок `editorial_*` из diagnostics: `python3 /home/maksim/.hermes/digest/scripts/verify_ingest_rollout.py`.

## Диагностические задачи

- `Military Digest Model Dispatcher` — переключение провайдера, каждые 10 мин
- `Military Digest Cleanup` — очистка диагностических хвостов, ежедневно 04:10

## Паритет артефактов (cron-обёртка vs email-пайплайн)

После правок, влияющих на оркестратор или assemble, имеет смысл сравнить ключевые файлы при **одинаковом** `DIGEST_PIPELINE_BACKEND` и режиме (`HERMES_DIGEST_MODE` / `--mode`):

1. Прогон канала cron: `python3 /home/maksim/.hermes/scripts/digest_collect_sources.py` (с нужными env).
2. Прогон email-пайплайна: `python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --mode daily` (без `--no-multi-agent-pipeline`, тот же backend).
3. Сравнить `digest/runtime/news_assessments_latest.json` (структура оценок) и `digest/runtime/digest_draft_latest.json` (черновик после assemble): совпадение не гарантировано побайтно (разное время/LLM), но признаки «пустого» оркестратора (отсутствие прохода evidence) должны исчезать в обоих путях.

Автоматическая проверка наличия общих стадий в репозитории: `python3 -m unittest digest.tests.test_digest_entrypoint_parity -v`.

Файл `~/.hermes/.skills_prompt_snapshot.json` (не в git): manifest навыков пересобирается Hermes при расхождении mtime/size; подробности — [`digest/_archive/skills/README.md`](/home/maksim/.hermes/digest/_archive/skills/README.md).

## Runbook проверки источников

Каталог **256** источников в [`digest/sources.yaml`](/home/maksim/.hermes/digest/sources.yaml) (`source_catalog`: RSS, websites, Telegram, X/social_browser, aggregators).

**Операционный полный каталог (прогон 3, с 2026-05-20):** RSS + Telegram + X + aggregators (**без** `type: website`, ~117 источников). Файл [`digest/sources_operational_full.yaml`](/home/maksim/.hermes/digest/sources_operational_full.yaml) — пересборка: `python3 digest/scripts/build_sources_operational_full.py`. Websites (136) — отдельная фаза, не блокирует cron.

**Hybrid RU lemmatization:** `digest_pipeline.relevance.lemmatize_ru: true` → `HERMES_HYBRID_LEMMATIZE_RU=1` (pymorphy3, hybrid prefilter). По умолчанию в `apply_collect_env`.

**Pre-hybrid translate (AR/CJK без латиницы):** `digest_pipeline.relevance.prefilter_translate.enabled: true` → `HERMES_PREFILTER_TRANSLATE=1`. Перевод title/body на RU до hybrid/vector; лимиты: `max_items` 80, `body_chars` 600, `batch_size` 8. Метрики: `evidence_table_latest.json` → `hybrid_filter.prefilter_translate`. Откат: `enabled: false` или `git apply -R digest/patches/prefilter_translate_no_latin.patch`.

**LM Studio `qwen/qwen3.5-9b`:** Context Length **n_ctx = 131072** (синхронизировано с `config.yaml` → `digest_pipeline.lmstudio_recommended_n_ctx`). На RTX 3060 (12 ГБ VRAM) допустимо только при **одном** загруженном инстансе (без `qwen/qwen3.5-9b:2`): **Max concurrent predictions = 1**, **Max instances loaded per model = 1**; для скорости — **KV Cache Quantization Q8** (K и V) и **Flash Attention**. Профили дайджеста: `reasoning_effort: none` (qwen поддерживает только on/off; `medium` форсировался в thinking). При OOM — не поднимать n_ctx; при `context length exceeded` — урезать промпты, не откатывать Hermes на 262144 без смены настроек в LM Studio.

Импорт/аудит закладок:

- `python3 /home/maksim/.hermes/digest/scripts/bookmark_catalog_migrate.py --audit`
- `python3 /home/maksim/.hermes/digest/scripts/bookmark_catalog_migrate.py --import` (создаёт backup `sources.yaml.backup_*`)

Приёмка одного или всех источников:

- `python3 /home/maksim/.hermes/digest/scripts/source_probe.py --id reliefweb_updates`
- `python3 /home/maksim/.hermes/digest/scripts/source_probe.py --limit 10`

X.com (сессия для cron 05:30, в т.ч. `x_ecofinagency`, `x_africacdc`):

- Обновить storage_state: `bash /home/maksim/.hermes/digest/scripts/refresh_x_com_storage_state.sh`
- Вручную (если нет `auth_token`): войти на https://x.com в Chromium, закрыть браузер, снова запустить скрипт выше
- Альтернатива: `python3 /home/maksim/.hermes/digest/scripts/x_export_storage_state.py --from-chromium ~/.config/chromium/Default`
- Проверка: `python3 /home/maksim/.hermes/digest/scripts/agent_capability_audit.py` → `x_storage_state.auth_token: true`
- Пакетный тест X: `python3 /home/maksim/.hermes/digest/scripts/x_social_browser_batch_test.py`

ReliefWeb RSS (`reliefweb_updates`, [updates/rss.xml](https://reliefweb.int/updates/rss.xml)):

- FlareSolverr: `docker compose -f ~/flaresolverr/docker-compose.yml ps` (порт 8191, healthy)
- VPN перед сбором: `python3 /home/maksim/.hermes/digest/scripts/vpn_guard.py ensure_pipeline`
- Проба ленты: `python3 /home/maksim/.hermes/digest/scripts/source_probe.py --id reliefweb_updates`
- В каталоге для ленты задан `fetch_profile: flaresolverr` (цепочка static → playwright → flare в `collect_single_feed`)

Embedding-стек (cron **05:30** / **17:30**, векторная кластеризация):

- Прокси: `hermes-embedding-proxy.service` (user systemd), порт **8092**, health: `curl -s http://127.0.0.1:8092/healthz`
- LMStudio на `192.168.2.107:1234` с моделью **`text-embedding-mxbai-embed-large-v1`** (загружена и отвечает на `/v1/embeddings`)
- Preflight (автоматически в [`digest_collect_sources_0630.py`](/home/maksim/.hermes/scripts/digest_collect_sources_0630.py); при сбое collect не стартует, exit 2):

```bash
python3 /home/maksim/.hermes/digest/scripts/ensure_embedding_stack.py
systemctl --user status hermes-embedding-proxy.service
systemctl --user enable hermes-embedding-proxy.service   # автозапуск (ожидается enabled)
```

- Cron env: [`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py) → `HERMES_EMBEDDING_BASE_URL=http://127.0.0.1:8092/v1`, timeout 20, batch 64
- Аудит: `python3 /home/maksim/.hermes/digest/scripts/agent_capability_audit.py` → `embedding_proxy` с `lmstudio_ok`, `embeddings_ok`, `model_in_catalog`
- Если LMStudio недоступен: поднять сервер на хосте `192.168.2.107`, загрузить embedding-модель; прокси перезапуск: `systemctl --user restart hermes-embedding-proxy.service`

### Strict sources v2 (публикация)

Боевые дефолты в [`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py) (также через `digest_telegram_publish_direct._apply_publish_env`):

| Переменная | Значение | Назначение |
|------------|----------|------------|
| `DIGEST_SOURCES_STRICT` | `1` | ИСТОЧНИКИ только из `events_used` / `paragraph_bindings`, без `rest` |
| `DIGEST_SOURCES_STRICT_RESOLVE_BASE` | `1` | `ev_x__vN` → `ev_x` + citation из pipeline |
| `DIGEST_PRE_PUBLISH_CHECK` | `1` | Проверка перед Telegram |
| `DIGEST_PUBLISH_GATE_STRICT` | `1` | Блокировать publish при fail pre_check |
| `DIGEST_SOURCES_RELEVANCE_CHECK` | `1` | Покрытие абзацев URL |
| `DIGEST_SOURCES_RELEVANCE_ORDER` | `0` | Без fuzzy-сортировки источников |

Откат: `DIGEST_SOURCES_STRICT=0` (временно).

Приёмка после сборки:

```bash
cd /home/maksim/.hermes
export DIGEST_SOURCES_STRICT=1 DIGEST_PRE_PUBLISH_CHECK=1 DIGEST_PUBLISH_GATE_STRICT=1
python3 digest/scripts/verify_full_pipeline_run.py --since-minutes 180
python3 digest/scripts/digest_pre_publish_check.py
python3 scripts/digest_telegram_publish_direct.py
```

### Базовый прогон (cron / pipeline)

Дефолт: [`digest/sources_operational_full.yaml`](/home/maksim/.hermes/digest/sources_operational_full.yaml) (~117, **без websites**). Мастер с websites: [`digest/sources.yaml`](/home/maksim/.hermes/digest/sources.yaml). Пересборка: `python3 digest/scripts/build_sources_operational_full.py`. Диагностика — явный `HERMES_DIGEST_SOURCES_FILE` (`sources_rss_only.yaml`, `sources_x_only.yaml`, …).

Обёртки (без override env):

- `python3 /home/maksim/.hermes/scripts/digest_collect_sources.py` — on-demand (профиль `daily_ondemand`)
- `python3 /home/maksim/.hermes/scripts/digest_collect_sources_0630.py` — cron 05:30 (`daily_full`)
- `python3 /home/maksim/.hermes/scripts/digest_collect_sources_1730.py` — cron 17:30 (`daily_full`)
- `python3 /home/maksim/.hermes/scripts/digest_collect_sources_1830.py` — устаревший alias → `digest_collect_sources_1730.py`
- `python3 /home/maksim/.hermes/scripts/digest_collect_sources_weekly.py` — cron пн 07:00 (`weekly_full`)
- `python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --mode daily` — email-пайплайн с тем же каталогом

В stdout обёрток ищите маркер: `## DIGEST_SOURCES_CATALOG path=...`

Переменная окружения **`HERMES_DIGEST_WINDOW_HOURS`** (целое число часов): окно включения публикаций в evidence для режима **daily** в [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py). Для cron-слотов **05:30** / **17:30** профиль `daily_full` выставляет **12 часов** (два выпуска в сутки покрывают 24 ч без дублирования 48-часового окна). Режим **weekly** не затрагивается.

### Диагностика конвейера и orphan-воркеры

```bash
python3 /home/maksim/.hermes/digest/scripts/digest_pipeline_health.py
python3 /home/maksim/.hermes/digest/scripts/digest_editorial_diagnostics.py
python3 /home/maksim/.hermes/digest/scripts/digest_reap_workers.py --dry-run
python3 /home/maksim/.hermes/digest/scripts/kpi_report.py --days 7
```

Дожим после обрыва cron (оркестратор жив, assemble/editorial не выполнены):

```bash
/home/maksim/.hermes/digest/scripts/digest_wait_orchestrator_then_finish.sh --pid ORCH_PID --run-id RUN_ID
# опционально контрольный прогон 12 ч после паузы LM:
# ... --control-12h --pause-sec 1800
```

Рекомендация в `digest_pipeline_health.py`: `wait` (прогон жив), `ok_to_publish`, `reap_or_investigate`. При **живом** прогрессе (`events_done` растёт, mtime артефактов <15 мин) процессы **не** завершать. KPI за 7 дней — ежедневная проверка после внедрения.

VPN (только вручную через Amnezia GUI — **HERMES_VPN_MANUAL_ONLY=1** по умолчанию в cron/collect):

- Перед сбором: включите VPN в приложении Amnezia на хосте Hermes.
- Опционально зарегистрировать для телеметрии (не поднимает второй VPN):
  `python3 /home/maksim/.hermes/digest/scripts/vpn_controller.py connect --profile germaniya_156_118 --prefer external`
- Pre-check пайплайна: `python3 /home/maksim/.hermes/digest/scripts/vpn_guard.py ensure_pipeline`
- Статус: `python3 /home/maksim/.hermes/digest/scripts/vpn_controller.py status`
- Hermes **не** вызывает `vpn_controller ensure` / self-managed xray при manual-only.
- `HERMES_VPN_PROBE_URLS` (cron): `https://t.me,https://www.newsnow.co.uk` — **без** Reuters/BBC (antibot на curl).
- **web_render** (обязателен для websites/X): `systemctl --user status hermes-web-render.service` → порт **8090**, `curl -s http://127.0.0.1:8090/healthz`
- BBC website в дайджесте: `playwright_stealth_geo` + VPN; диагностика: `python3 .../source_probe.py --id bm_bbc_com` (пробел после `.py`).
- Legacy автоподъём (если когда-нибудь понадобится): `HERMES_VPN_MANUAL_ONLY=0` и `vpn_controller ensure`.

Browser/Chromium fallback:

- Настройте `HERMES_BROWSER_FALLBACK_CMD` для антибот-источников (пример: запуск browser workflow c URL аргументом).
- После прогона проверяйте блок `browser_fallback` в runtime payload.
- Рекомендуемое значение:
  - `HERMES_BROWSER_FALLBACK_CMD: python3 /home/maksim/.hermes/scripts/hermes_browser_fallback.py`
- Когда включать Chromium-first:
  - `403/429`, `challenge`, пустой контент на JS-heavy страницах, нестабильная отдача HTML.
- Обязательный порядок проверки после прогона:
  - `source_inventory_latest.json` -> `source_queue_latest.json` -> `news_assessments_latest.json` (поле `browser_fallback`).
- Критерии успешного fallback:
  - `ok=true` в JSON-ответе fallback-команды,
  - есть `status_code` или непустой `title`,
  - нет превышения бюджетов по времени/ретраям класса источника.
- В режиме partial/error:
  - помечайте события как требующие верификации,
  - усиливайте подтверждение через первичные источники,
  - не заявляйте полное покрытие источников.

Ключевые runtime-артефакты:

- `/home/maksim/.hermes/digest/runtime/source_inventory_latest.json` — инвентаризация и матрица источников.
- `/home/maksim/.hermes/digest/runtime/source_queue_latest.json` — приоритетная очередь обхода источников.
- `/home/maksim/.hermes/digest/runtime/news_assessments_latest.json` — availability и сводные ограничения.
- `/home/maksim/.hermes/digest/runtime/gpu_degradation_metrics_latest.json` — единые метрики деградации GPU по профилям.
- `/home/maksim/.hermes/digest/runtime/source_pipeline_acceptance_report.md` — итоговый приемочный отчет.

Проверка качества в режиме деградации:

- Для high/critical тем не отключать quality gates.
- Исключать дубликаты без новизны и события без подтверждения первоисточником.
- Контролировать top-N приоритетов очереди: ранние и часто используемые источники должны быть первыми только при достаточной верифицируемости.

## Чек-лист регрессии после изменений пайплайна

1. `python3 /home/maksim/.hermes/digest/scripts/run_digest_pipeline.py --help` — в справке есть `--no-multi-agent-pipeline`.
2. По возможности `--dry-run-email` для `daily` без реальной отправки.
3. Наличие и осмысленность `digest/runtime/digest_draft_latest.json`, `digest/runtime/news_assessments_latest.json`.
4. `digest/runtime/email_outbox/pending/` — не застревает ли drain (см. SMTP runbook).
5. Опционально: `python3 /home/maksim/.hermes/digest/scripts/digest_telegram_send.py --dry-run --file digest/runtime/digest_draft_latest.json --field <ключ>` — длина текста.
6. Задачи в [`cron/jobs.json`](/home/maksim/.hermes/cron/jobs.json): поля `last_status` / `last_delivery_error` для Military Digest.

## Политика хранения

- Выходы cron и runtime-артефакты старше 14 дней удаляются.
- Большие логи (`agent.log`, `errors.log`, `cron_output.log`) подрезаются до последних 4000 строк.

## Новые источники: Африка (Того) — 2026-05-15

### Резюме изменений

Добавлено **11 новых источников** из Того и Африки для расширения географического покрытия дайджеста:
- **7 RSS-каналов** (статический HTTP, `static_http`)
- **4 веб-источника** (JS-рендер, `playwright_stealth`)

### Обновлённые метаданные

| Показатель | До | После | Изменение |
|------------|-----|-------|-----------|
| total_sources | 70 | 81 | +11 |
| rss | 15 | 22 | +7 |
| website | 9 | 13 | +4 |

### Добавленные RSS-источники (7)

#### Регион: Africa/West/Togo

1. **lenouveaureporter_politique** — Le Nouveau Reporter (Politique)
   - URL: https://lenouveaureporter.com/feed/
   - Класс: C3 | Направление: media
   - Notes: Политические новости Того

2. **ecofinagency_main** — Ecofin Agency
   - URL: /component/obrss/agency (https://www.ecofinagency.com)
   - Класс: C3 | Направление: media
   - Notes: Финансово-экономические новости Того

3. **icilome_main** — Icilome
   - URL: https://icilome.com/feed/
   - Класс: C3 | Направление: media
   - Notes: Информационный портал Того

#### Регион: Global/Africa

4. **africacdc_main** — Africa CDC
   - URL: https://africacdc.org/feed/
   - Класс: C2 | Направление: official
   - early_signal: true
   - Notes: Африканский центр по контролю заболеваний

5. **impulsradioafrica_main** — Impuls Radio Africa
   - URL: https://impulsradioafrica.online/feed/
   - Класс: C3 | Направление: media
   - Notes: Пан-африканская радио-медиа платформа

6. **imnews_main** — ImNews
   - URL: https://imnews.impulsradioafrica.online/feed/
   - Класс: C3 | Направление: media
   - Notes: Новостной сервис Impuls Radio Africa

7. **republiquetogolaise_official** — République Togolaise (Official)
   - URL: /com-obrss/feed/3-feed-rtg-cedeao/feed (https://www.republiquetogolaise.tg)
   - Класс: C1 | Направление: official
   - early_signal: true
   - Notes: Официальный государственный портал Того

### Добавленные веб-источники (4)

#### Регион: Africa/West/Togo

1. **togobreakingnews_main** — Togo Breaking News
   - URL: https://togobreakingnews.info/
   - Класс: C3 | Направление: media
   - fetch_profile: playwright_stealth
   - Notes: Новостной портал Того (требует browser-fallback)

2. **republiquetogo_main** — République Togolaise
   - URL: https://www.republicoftogo.com/
   - Класс: C3 | Направление: media
   - fetch_profile: playwright_stealth
   - Notes: Информационный портал Того (требует browser-fallback)

3. **togofirst_main** — Togo First
   - URL: https://www.togofirst.com/en
   - Класс: C3 | Направление: media
   - fetch_profile: playwright_stealth
   - Notes: Новостной портал Того (требует browser-fallback)

#### Регион: Global

4. **newsnow_us** — NewsNow US
   - URL: https://www.newsnow.com/us/
   - Класс: C3 | Направление: aggregator
   - fetch_profile: playwright_stealth
   - Notes: Агрегатор новостей (требует ручного выбора под-источников)

### Технические детали

- **collection_mode**: rss для RSS-каналов, http для веб-источников
- **fallback_mode**: browser_first для всех новых источников
- **fetch_profile**: 
  - `static_http` для RSS-каналов (минимальная нагрузка)
  - `playwright_stealth` для веб-источников (JS-рендер)

- **access_profile**: open (все источники публичные)
- **early_signal**: true только для официальных источников (Africa CDC, République Togolaise)

### Конфигурация

- Файл: `/home/maksim/.hermes/digest/sources.yaml`
- Скрипт автоматизации: `/home/maksim/.hermes/digest/scripts/add_african_sources.py`
- Отчёт о добавлении: `/home/maksim/.hermes/digest/source_addition_report_20260515.md`

### Проверка доступности

Все веб-источники проверены через браузер:
- ✅ https://togobreakingnews.info/ — доступен, содержит свежие новости (9-13 мая 2026)
- ✅ https://www.republicoftogo.com/ — доступен, содержит свежие новости (13-14 мая 2026)

### Следующие шаги

1. Мониторинг сбора данных от новых источников в следующих запусках дайджеста
2. Проверка работы browser-fallback для веб-источников с JS-рендером
3. Анализ раннего сигнала (early_signal) от Africa CDC и République Togolaise
4. Документирование проблем при сборе данных и их решение

## По-блочная публикация (пилот: Украина, Ближний Восток, Европа)

Включено через env (см. [`digest_collect_env.py`](/home/maksim/.hermes/digest/scripts/digest_collect_env.py)):

- `DIGEST_PUBLISH_BY_REGION=1`
- `DIGEST_REGION_BLOCK_ORDER=europe,ukraine,middle_east` (или `DIGEST_REGION_BLOCKS` — устаревший алиас)

**Порядок Telegram (v2):** шапка + дата (мск) + **запевка** → **Европа** → **Украина** → **Ближний Восток** (каждый блок ≤10k + отдельное `ИСТОЧНИКИ:`) → **Прочее и выпавшие хвосты** → **ЗАКЛЮЧЕНИЕ** + источники. Блоки с `language_ok=false` не публикуются. Обычно 11–13 сообщений.

**Артефакт:** `digest/runtime/digest_blocks_latest.json`

**Чеклист качества текста (v4) после прогона:**

```bash
python3 -m json.tool /home/maksim/.hermes/digest/runtime/digest_quality_latest.json | head -40
```

- `kpi.verification_prefix_count` = 0 (в теле нет «По данным мониторинга; требует верификации»)
- `kpi.intro_char_count` ≥ 80 (запевка не пустая)
- `critical` не содержит `verification_prefix_in_body`, `intro_missing_or_short`
- В Telegram: заключение РФ — **отдельное** сообщение «ЗАКЛЮЧЕНИЕ», не внутри «Украина»
- Ops-чат `DIGEST_OPS_TELEGRAM_CHAT_ID`: алерт при `critical` / `quality_flag=low`

**Сборка вручную после orchestrator:**

```bash
python3 /home/maksim/.hermes/digest/scripts/digest_blocks_assembly.py --mode daily
```

**Прямая доставка в Telegram:**

```bash
python3 /home/maksim/.hermes/scripts/digest_telegram_publish_direct.py
```

**Откат:**

```bash
git checkout main
# или
git apply -R /home/maksim/.hermes/patches/region-blocks.patch
export DIGEST_PUBLISH_BY_REGION=0
```

**Отключить без отката кода:** `DIGEST_PUBLISH_BY_REGION=0` в окружении cron / `.env`.
