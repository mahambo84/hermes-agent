---
id: mtproto-fetch
name: MTProto Fetch
version: 1.0
inputs:
  - handle: string (required, e.g. @rybar)
  - limit: int (default 20)
  - since_utc: ISO-8601 (optional)
outputs:
  - list of TelegramPost
required_tools:
  - web (mtproto_fetch)
required_services:
  - Pyrogram session (digest/runtime/tg_sessions/digest_user.session)
---

# Skill: MTProto Fetch

Ad-hoc доступ агента к Telegram-каналам через MTProto. Используется когда
пользователь просит «посмотри, что пишет @rybar» в чате, либо когда
конвейер собирает сводку и нужна свежая Telegram-выдача.

## Когда использовать

* Закрытые каналы (требуется подписка с аккаунта `+79266004314`).
* Открытые каналы с anti-bot на `t.me/s/` (Cloudflare, FloodWait).
* Нужны метаданные канала (members_count, description).

## Когда НЕ использовать

* Каналы с >50k постов в окне — нагрузка на Pyrogram.
* Когда `mtproto_fetch.is_available() == False` — fallback на `web_render`
  для `https://t.me/s/{alias}`.

## Безопасность

* Session-файл — секрет уровня пароля от аккаунта. `chmod 600`.
* При FLOOD_WAIT клиент уходит в backoff; не нужно заново логиниться.

## Преконсиции

```bash
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session
grep -q '^TELEGRAM_API_ID=' /home/maksim/.hermes/.env
```

## См. также

* `digest/docs/RUNBOOK_TELEGRAM_MTPROTO.md`
