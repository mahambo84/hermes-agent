# RUNBOOK: Telegram MTProto через Pyrogram

Документ описывает, как поднять и сопровождать MTProto-канал доступа Hermes
к Telegram-источникам (открытым и закрытым).

## 1. Зачем MTProto

Через `t.me/s/{handle}` (web preview):
- работает только для **открытых** каналов,
- видны только публичные посты (без медиа-полей, без edits, без service messages),
- зависит от ratelimit Telegram-CDN, часто сваливается в anti-bot.

Через MTProto (Pyrogram):
- доступны **закрытые** каналы (после подписки аккаунтом-юзером),
- стабильный сбор сообщений с фильтром по `since_utc`,
- можно резолвить handle `@username → chat_id`, метаданные канала.

## 2. Артефакты

- Клиент: `digest/scripts/telegram_mtproto_client.py`
- Логин-скрипт: `digest/scripts/telegram_mtproto_login.py`
- Хранилище сессии: `${TELEGRAM_SESSION_DIR}` (по умолчанию `digest/runtime/tg_sessions/`)
- Журнал коррекций handle: `digest/runtime/handle_corrections.log`

## 3. Переменные окружения (`/home/maksim/.hermes/.env`)

```bash
TELEGRAM_API_ID=<my.telegram.org → API development tools → App api_id>
TELEGRAM_API_HASH=<my.telegram.org → App api_hash>
TELEGRAM_PHONE=+79266004314
TELEGRAM_SESSION_DIR=/home/maksim/.hermes/digest/runtime/tg_sessions
```

> `TELEGRAM_API_ID` и `TELEGRAM_API_HASH` пользователь получает один раз
> на https://my.telegram.org → API development tools.

## 4. Первичная авторизация (одноразовая, ручная)

```bash
cd /home/maksim/.hermes
hermes-agent/venv/bin/python digest/scripts/telegram_mtproto_login.py
```

Скрипт:
1. читает `.env`,
2. подключается к Telegram MTProto от лица `TELEGRAM_PHONE`,
3. ждёт SMS-код, при необходимости — 2FA-пароль,
4. создаёт `tg_sessions/digest_user.session`.

После создания сессии Hermes может стартовать клиент без интерактивного
ввода — Pyrogram восстановит логин из session-файла.

> **ВАЖНО:** session-файл — секрет уровня пароля от аккаунта. Проверьте
> `chmod 600` и убедитесь, что `digest/runtime/tg_sessions/` исключён из
> бэкапов в публичные сторы.

## 5. Использование клиента

```python
from telegram_mtproto_client import TelegramMTProtoClient

client = TelegramMTProtoClient()
if client.is_available():
    posts = client.get_recent_posts("@rybar", limit=20)
    for p in posts:
        print(p.posted_at, p.text[:80])
else:
    print("MTProto unavailable:", client.availability_reason())
```

В collect_sources MTProto уже вшит в `_fetch_telegram_one`. Поведение:

1. Пытаемся MTProto.
2. При `USERNAME_INVALID` — резолвим handle, пишем рекомендацию в `handle_corrections.log`.
3. При FloodWait/тайм-ауте — fallback на `t.me/s/{handle}` (статика, через `web_render` если нужно).
4. Если оба ушли в ноль — источник попадает в `degradation_postmortem.log`.

## 6. Обновление списка handle

`source_health_check.py` отмечает источники с `recommendation: handle_resolve`.
Применить рекомендации:

```bash
hermes-agent/venv/bin/python digest/scripts/apply_source_health_routing.py --dry-run
hermes-agent/venv/bin/python digest/scripts/apply_source_health_routing.py
```

Скрипт делает бэкап `sources.yaml.bak.<ts>` перед изменениями.

## 7. Диагностика

| Симптом | Действие |
|---|---|
| `availability_reason()` = `telegram_api_id_missing` | Проверьте `.env`, перезапустите оболочку (cron подхватывает env через `EnvironmentFile`). |
| `session_file_missing` | Запустите `telegram_mtproto_login.py`. |
| `FLOOD_WAIT` | Нормально при превышении rate-limit (60–300 c). Клиент уходит в backoff и сам возобновляет. |
| `USERNAME_INVALID` | Канал переименован/удалён → правка handle через `apply_source_health_routing.py`. |
| Закрытый канал не отдаёт посты | Аккаунт `+79266004314` должен быть подписан на канал (приглашение через инвайт-ссылку). |

## 8. Безопасность

- Session-файл хранит долгоживущий auth_key — **физическая защита диска**.
- Запрещено пересылать `tg_sessions/*` в логах/телеграмах/cloud-бэкапах.
- При компрометации: на Telegram → Settings → Devices → Terminate session,
  удалить файл, повторить логин.
