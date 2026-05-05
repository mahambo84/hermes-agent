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

## Плановые выпуски

- `Military Digest 06:30` — автоматически в 06:30
- `Military Digest 18:30` — автоматически в 18:30

### Два контура доставки (куда «приходит» дайджест)

1. **Планировщик Hermes** ([`cron/jobs.json`](/home/maksim/.hermes/cron/jobs.json)): поле `deliver` у задач (например `telegram,email:hramof@mail.ru`) — доставка через агента после прогона skill **military-digest**. Результаты сохраняются в `cron/output/<job_id>/`. Это основной канал «чат Hermes / Telegram + указанный email».

2. **Системный cron** на машине пользователя: [`digest/scripts/run_digest_pipeline.sh`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.sh) (`daily` в 06:30 и 18:30 МСК, `weekly` в пн 07:00 МСК при `TZ=Europe/Moscow`). Отправляет **только email** через очередь `digest/runtime/email_outbox/` с **исходящим SMTP Gmail** (`channel_pref: gmail`). Получатель по умолчанию: **`hramof@mail.ru`** (если в `.env` не задан `EMAIL_PRIMARY_RECIPIENT`). Переменные: `GMAIL_EMAIL`, `GMAIL_APP_PASSWORD`, опционально `EMAIL_PRIMARY_RECIPIENT` (тот же mail.ru). Флаг `--recipients` в [`run_digest_pipeline.py`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py) переопределяет список.

Если «не пришло утром», проверьте оба контура: чат Hermes/Telegram, затем `email_outbox/pending/` и [`digest/SMTP_DELIVERY_RUNBOOK.md`](/home/maksim/.hermes/digest/SMTP_DELIVERY_RUNBOOK.md).

### Эталонный пользовательский crontab (источник правды)

Фактическая конфигурация — вывод `crontab -l` на хосте Hermes. Ожидаемые строки (дубликаты не добавлять):

- `30 6 * * *` и `30 18 * * *` → `run_digest_pipeline.sh daily`
- `0 7 * * 1` → `run_digest_pipeline.sh weekly`
- `*/10 * * * *` → `digest/scripts/email_outbox.py drain` (ретраи SMTP)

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
| `RSS_FEED_RETRY_COUNT` | В [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py): число **дополнительных** попыток RSS при 502/503/504 (по умолчанию 2). |
| `DIGEST_DELEGATION_PARENT_TOOLSETS` | Список через запятую toolsets родителя делегирования (по умолчанию `delegation,web,file,browser,skills`). |
| `DIGEST_MULTI_AGENT_TIMEOUT_SEC` | Таймаут секунд на шаг `multi_agent` в [`run_digest_pipeline.py`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py); иначе берётся из внутренней таблицы (daily 1800 / weekly 3600). Для delegate на GPU имеет смысл 3600+. |
| `DIGEST_TELEGRAM_BOT_TOKEN`, `DIGEST_TELEGRAM_CHAT_ID` | Для опциональной ручной отправки текста: [`digest/scripts/digest_telegram_send.py`](/home/maksim/.hermes/digest/scripts/digest_telegram_send.py). |
| `delegation.max_concurrent_children` в `config.yaml` | Должно быть ≥ 3 для одного `delegate_task` с тремя leaf-задачами на событие. |

Эмбеддинги в evidence (`vector.nearest_neighbors` в [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py)) при включённом флаге выше; оркестратор их не пересчитывает.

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

Базовый прогон:

- `python3 /home/maksim/.hermes/scripts/digest_collect_sources.py`
- `python3 /home/maksim/.hermes/scripts/digest_collect_sources_weekly.py`

Переменная окружения **`HERMES_DIGEST_WINDOW_HOURS`** (целое число часов): окно включения публикаций в evidence для режима **daily** в [`collect_sources.py`](/home/maksim/.hermes/digest/scripts/collect_sources.py). Если не задана, используется **48 часов**, в соответствии с `policies.novelty.window_hours` в [`contracts.yaml`](/home/maksim/.hermes/digest/contracts.yaml). Режим **weekly** не затрагивается.

VPN pre-check (обязателен для geo-restricted источников):

- `python3 /home/maksim/.hermes/digest/scripts/vpn_guard.py ensure_pipeline`
- `python3 /home/maksim/.hermes/digest/scripts/vpn_controller.py status`
- `python3 /home/maksim/.hermes/digest/scripts/vpn_controller.py ensure`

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
