# Руководство: инцидент SMTP-доставки дайджестов

## Настройка cron-ветки по умолчанию

- Исходящая почта: **Gmail SMTP** (`smtp.gmail.com`, переменные `GMAIL_EMAIL`, `GMAIL_APP_PASSWORD`; при необходимости `GMAIL_SMTP_HOST` / `GMAIL_SMTP_PORT`).
- Очередь [`digest/scripts/email_outbox.py`](/home/maksim/.hermes/digest/scripts/email_outbox.py) отправляет только каналом **`gmail`**.
- Получатель дайджеста: **`EMAIL_PRIMARY_RECIPIENT=hramof@mail.ru`**; если переменная не задана, пайплайн подставляет этот адрес ([`run_digest_pipeline.py`](/home/maksim/.hermes/digest/scripts/run_digest_pipeline.py), `resolve_recipients`).
- Яндекс SMTP не используется как основной канал для `run_digest_pipeline` / outbox (резерв возможен только при ручной смене `channel_pref` в метаданных очереди).

## Цель
Быстро локализовать и устранить сбой email-доставки cron-дайджестов (`daily`, `weekly`) без остановки всего конвейера.

## Симптомы
- В `cron/jobs.json` у job появляется `last_delivery_error` с `Email send failed`.
- В логах есть сообщения `SMTP connection failed` или `Connection timed out`.
- В Telegram доставка проходит, а email нестабилен или отсутствует.

## Быстрая диагностика
1. Проверить факт сбоя по job:
   - `Military Digest 06:30` (`80e6e9a1e0ba`)
   - `Military Digest 18:30` (`98f607388167`)
   - `Military Digest Weekly 06:30` (`7c4a1d9e2f30`)
2. Проверить сеть до SMTP:
   - DNS резолв `smtp.gmail.com`
   - TCP 587/465/25
   - STARTTLS на 587
3. Проверить логи:
   - `~/.hermes/logs/agent.log`
   - `~/.hermes/logs/errors.log`
4. Проверить тайминги (утро/вечер), чтобы отловить плавающую деградацию.

## Оперативное исправление
- Таймауты и ретраи SMTP задаются через переменные:
  - `EMAIL_SMTP_CONNECT_TIMEOUT` (по умолчанию 120)
  - `EMAIL_SMTP_SEND_TIMEOUT` (по умолчанию = connect timeout)
  - `EMAIL_SMTP_MAX_RETRIES` (по умолчанию 3)
  - `EMAIL_SMTP_RETRY_BACKOFF_SEC` (по умолчанию 2)
- При кратковременных сбоях система повторяет подключение с увеличивающейся паузой.

## Наблюдаемость и алерты
- В `gateway.platforms.email` пишутся структурные записи:
  - `operation`, `host`, `port`, `timeout`, `attempt`, `elapsed_ms`, `error`.
- В `cron.scheduler` включен алерт на серию SMTP таймаутов:
  - окно: `HERMES_SMTP_ALERT_WINDOW_SEC` (по умолчанию 900 сек)
  - порог: `HERMES_SMTP_ALERT_THRESHOLD` (по умолчанию 3)
  - при превышении появляется запись `ALERT smtp_delivery_timeouts threshold_exceeded ...`

## Безопасный перезапуск
Использовать только штатный путь:
- `systemctl restart hermes-agent`
- `systemctl status hermes-agent`

Не использовать каскадные ручные `kill` команды, чтобы не оставлять сервис в промежуточном состоянии.

## Критерии восстановления
- Не менее 3 последовательных доставок без `Connection timed out`.
- `last_delivery_error` очищается у новых успешных запусков.
- Письма фактически приходят в целевой ящик.

## Если проблема повторяется
- Зафиксировать сетевую матрицу по времени суток.
- Передать в ИБ/сеть с фактами: порт, время, ошибка, длительность.
- Временно оставить Telegram как резервный канал, не отключая email полностью.

## Расширенный сценарий: «доходит тест, не доходит дайджест»

Это симптом не сетевого, а доставочного сбоя — почти всегда одна из 4 причин.
Алгоритм проверки:

### 1. Запуск диагностики (read-only)

```bash
hermes-agent/venv/bin/python digest/scripts/email_failure_matrix.py --days 14
cat digest/runtime/email_failure_matrix.json | jq '.summary, .smtp_attempts_count'
```

### 2. Изоляция: тест с реальным телом дайджеста

```bash
hermes-agent/venv/bin/python digest/scripts/email_repro.py \
    --targets hramof@mail.ru,hramof@gmail.com,$EMAIL_HOME_ADDRESS
```

- Если **mail.ru fail / Gmail success** → причина 2/3 (спам-фильтр, SPF/DMARC).
- Если **fail везде** → причина 1/4 (размер тела, исходящий канал).

### 3. Причины и действия

| # | Причина | Действие |
|---|---|---|
| 1 | Тело дайджеста большое, SMTP закрывает соединение по timeout/size | Проверить `EMAIL_ATTACHMENT_SIZE_LIMIT`; вынести вложения > 4 MiB в `email_outbox/attachments/` (уже автоматизировано в `_send_email_with_attachment`). |
| 2 | MIME-структура — `multipart/mixed` без plain-only fallback → mail.ru reputation | Проверить, что письма уходят через обновлённый `_send_email` (`multipart/alternative`, `quoted-printable`, `Date`, `List-Unsubscribe`). Версия после H3. |
| 3 | `From` ≠ SMTP-аккаунту → SPF/DMARC fail | Проверить `EMAIL_DISPLAY_NAME`; адрес во `From` совпадает с `YANDEX_EMAIL`/`GMAIL_EMAIL` (зависит от активного канала). |
| 4 | Один сбой = потеря письма; нет retry | Перенесено на `digest/scripts/email_outbox.py drain` (cron каждые 5 мин). Очередь — `digest/runtime/email_outbox/{pending,sent,failed}/`. |

### 4. Использование email-outbox

```bash
# enqueue (внутренний помощник; обычно вызывается gateway.email при retry)
hermes-agent/venv/bin/python digest/scripts/email_outbox.py enqueue \
    --eml /tmp/digest.eml --recipient hramof@mail.ru --subject "Hermes digest" --job-id 80e6e9a1e0ba

# drain (cron хук)
hermes-agent/venv/bin/python digest/scripts/email_outbox.py drain

# list
hermes-agent/venv/bin/python digest/scripts/email_outbox.py list
```

Backoff: 60 → 180 → 600 → 1800 секунд. Через `EMAIL_OUTBOX_MAX_AGE_HOURS` (default 6) письмо уходит в `failed/` + Telegram-алерт через `kpi_report.py`.

### 5. Резервный канал и резервный получатель

В `.env`:

```bash
# Резервный получатель (если основной фейлит 2 запуска подряд)
EMAIL_BACKUP_RECIPIENT=hramof@gmail.com
# Резервный SMTP-канал для outbox.drain
EMAIL_FALLBACK_CHANNEL=gmail
```

Outbox перебирает каналы из `meta.channel_pref` — для cron-дайджеста по умолчанию **`[gmail]`**.

### 6. Алерты

- Hermes job: смотрите `last_delivery_error` в [`cron/jobs.json`](/home/maksim/.hermes/cron/jobs.json) и логи gateway.
- При попадании письма в `email_outbox/failed/` проверьте SMTP и сеть.
- Логи доставки — `digest/runtime/email_outbox/outbox.log` (JSONL).

## Чек-лист приёмки

- [ ] Тестовое письмо с реальным телом доходит на mail.ru во «Входящие» (не «Спам»).
- [ ] 5 последовательных дайджест-доставок без `last_delivery_error`.
- [ ] `email_failure_matrix.json` показывает `fail=0` за 7 дней.
- [ ] `email_outbox list` пусто или только `sent/`.
- [ ] pytest: `tests/test_email_mime.py` и `tests/test_email_outbox.py` зелёные.
