---
name: telegram-channels-monitor
description: Умный анализатор Telegram-каналов — показывает самое интересное за время отсутствия в интернете
tags: [telegram, social-media, monitoring, analysis]
related_skills: [news_digest_scheduler, newsnow_reader]
version: 3.2
last_updated: 2026-05-10
---

# Telegram Channels Smart Analyzer (v3)

Умный анализатор Telegram-каналов для оценки «самого интересного» за время отсутствия.  
Алгоритм детерминированный (без LLM), ориентирован на стабильный запуск в cron и управляемость через CLI.

## Текущая структура

- `smart_analyzer_final.py` — основной production-раннер
- `config.py` — CLI и конфигурация
- `client.py` — lifecycle клиента Telegram (`start/stop`)
- `collector.py` — сбор каналов и сообщений
- `scoring.py` — скоринг v3 (веса + штрафы за шум)
- `report.py` — генерация текстового отчёта
- `legacy/` — архив старых версий анализатора

## Скоринг v3.1 и метрики

Скор складывается из факторов:
- свежесть поста;
- наличие медиа;
- активность (структура текста);
- упоминания;
- просмотры (опционально: `--include-views`);
- бонус за пересланный контент;
- штраф за шум (односложные реакции, «ссылкоспам», эмодзи-шум).

Дополнительно в карточке поста выводятся:
- реакции (`N/A`, если API не возвращает);
- комментарии/реплаи (`N/A`, если недоступны);
- репосты/пересылки (`N/A`, если недоступны);
- тематический кластер поста;
- извлечённые сущности (опционально);
- `trend_delta` темы относительно предыдущего запуска (опционально).

## Установка

```bash
pip install pyrogram python-dotenv
```

## Переменные окружения

```bash
# Способ 1: Прямые переменные (для тестов)
export TELEGRAM_API_ID=24280306
export TELEGRAM_API_HASH=ВАШ_API_HASH

# Способ 2: Файл .env (рекомендуется для production)
echo "TELEGRAM_API_ID=24280306" >> ~/.hermes/digest/.env
echo "TELEGRAM_API_HASH=ВАШ_API_HASH" >> ~/.hermes/digest/.env
```

**Важно**: Секреты храните только в `.env`; убедитесь, что `.env` не попадает в git (добавьте в `.gitignore`).

## ⚠️ Критические пиллфоллы

### 1. Путь скрипта при запуске из cron (КРИТИЧНО)

**Проблема**: Скрипт блокируется при запуске из cron, если находится в `skills/social-media/telegram-channels-monitor/`.

**Ошибка**:
```
Blocked: script path resolves outside the scripts directory
         '/home/maksim/.hermes/skills/social-media/telegram-channels-monitor/smart_analyzer_final.py'
```

**Решение**: Скрипт должен быть скопирован в `/home/maksim/.hermes/scripts/` для cron-запусков:

```bash
# Разовая копия (первый раз)
cp /home/maksim/.hermes/skills/social-media/telegram-channels-monitor/smart_analyzer_final.py \
   /home/maksim/.hermes/scripts/smart_analyzer_final.py

# Проверка
ls -la /home/maksim/.hermes/scripts/smart_analyzer_final.py
```

**Почему это важно**: Cron-задачи требуют, чтобы скрипты находились в директории `/scripts/`. Без этого запуск будет заблокирован.

### 2. Отсутствие прямых ссылок на посты (ОГРАНИЧЕНИЕ ФОРМАТА)

**Важно**: Отчёты от cron-запусков **не содержат прямых ссылок** на посты — только заголовки с рейтингами. Это ограничение формата хранения данных в отчётах.

**Почему так**:
- Формат отчёта оптимизирован для краткости и скорости генерации
- Ссылки хранятся в отдельном JSON-хранилище, не экспортируемом в текстовый отчёт
- Для получения полных постов с ссылками нужно запускать скрипт в интерактивном режиме

**Как получить посты со ссылками**:

**Вариант А: Интерактивный анализ (рекомендуется)**
```bash
cd /home/maksim/.hermes/scripts && python3 smart_analyzer_final.py --all-subscriptions --max-age-hours 12
```

**Вариант Б: Поиск в исходном файле отчёта**
Полные данные с ссылками хранятся в:
- `/home/maksim/.hermes/cron/output/<job_id>/<datetime>.md` — cron отчёты (без ссылок)
- `/home/maksim/.hermes/digest/runtime/telegram_channels_monitor_full_report_maksim.md` — полный отчёт с ссылками

**Вариант В: Автоматический вывод ссылок**
```bash
cd /home/maksim/.hermes/scripts && python3 smart_analyzer_final.py --all-subscriptions --max-age-hours 12 --with-links
```

### 3. Сессия для мониторинга

Для Telegram Channels Monitor используется отдельная сессия `telegram_channels_monitor.session` (не `digest_user.session`). Перед запуском проверьте:

```bash
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/telegram_channels_monitor.session && echo "✅ Сессия найдена" || echo "❌ Сессия отсутствует"
```

### 4. FloodWait и graceful degradation

При >5 подряд FloodWait переключиться на `t.me/s/` через web render (graceful degradation). НЕ инициализировать клиент заново — это убьёт session.

### 5. Фильтрация по времени

При `--max-age-hours < 1` возможны ложные срабатывания из-за задержек API. Если канал обновляется редко, фильтр может отсечь все посты — проверяйте результат. В cron: синхронизируйте интервал запуска с `--max-age-hours`.

### 6. Rate Limiting

При частых запусках увеличьте `--base-delay-sec` или уменьшите `--global-rpm` для избежания блокировки API.

```bash
python3 smart_analyzer_final.py --channels skodakodiaq_chat,cyber_MipZ --limit 100 --top 5 --min-score 4
```

```bash
python3 smart_analyzer_final.py --all-subscriptions --safe-mode --limit 50
```

```bash
python3 smart_analyzer_final.py --all-subscriptions --safe-mode --with-entities --with-trend
```

## CLI параметры

- `--channels` — список каналов через запятую
- `--all-subscriptions` — анализ всех доступных подписок
- `--limit` — сколько сообщений запрашивать из каждого канала
- `--top` — сколько топ-постов выводить по каждому каналу
- `--min-score` — порог «активного» поста
- `--safe-mode` — продолжать выполнение при ошибках отдельных каналов
- `--include-views` — учитывать просмотры в скоринге, если они доступны
- `--with-entities` — извлекать сущности и выводить их в карточке поста
- `--with-trend` — считать тренд тем относительно прошлого запуска
- `--trend-store` — путь к JSON-хранилищу трендов тем
- `--session-file` — путь к файлу `.session`
- `--max-age-hours` — фильтровать посты старше указанного количества часов (по умолчанию: без ограничений)

### ⏰ Фильтрация по времени (--max-age-hours)

**Когда использовать:** Когда нужны только свежие события (например, оперативный мониторинг за последние 12–48 часов).

**Как работает:**
- Посты старше `--max-age-hours` полностью пропускаются
- В метриках каждого поста отображается точный возраст в часах (`age_hours`)
- Если все посты отфильтрованы, канал показывает предупреждение «Нет доступных сообщений»

**Примеры:**
```bash
# Только за последние 12 часов (оперативный мониторинг)
python3 smart_analyzer_final.py --max-age-hours 12

# За последние сутки (суточный дайджест)
python3 smart_analyzer_final.py --max-age-hours 24

# Без ограничений (исторический анализ)
python3 smart_analyzer_final.py  # --max-age-hours не указан
```
## ⚠️ Пиллфоллы

- **Путь скрипта**: Скрипт находится в `skills/social-media/telegram-channels-monitor/`, а не в `scripts/`. При запуске из cron используйте абсолютный путь.
- **Сессия для мониторинга**: Для Telegram Channels Monitor используется отдельная сессия `telegram_channels_monitor.session` (не `digest_user.session`). Убедитесь, что файл существует перед запуском.
- **FloodWait**: При >5 подряд FloodWait переключиться на `t.me/s/` через web render (graceful degradation). НЕ инициализировать клиент заново — это убьёт session.
- **Фильтрация по времени**: При `--max-age-hours < 1` возможны ложные срабатывания из-за задержек API. Если канал обновляется редко, фильтр может отсечь все посты — проверяйте результат. В cron: синхронизируйте интервал запуска с `--max-age-hours`.
- **Rate Limiting**: При частых запусках увеличьте `--base-delay-sec` или уменьшите `--global-rpm` для избежания блокировки API.

## Режим максимальной полноты ("Maximum Completeness Mode")

Для полного анализа всех подписок с детальной диагностикой используйте:

```bash
python3 smart_analyzer_final.py \
  --all-subscriptions \
  --limit 100 \
  --top 10 \
  --min-score 3.0 \
  --safe-mode \
  --include-views \
  --with-entities \
  --with-trend \
  --max-retries-per-chat 5 \
  --base-delay-sec 1.0 \
  --global-rpm 30 \
## Режим максимальной полноты (Maximum Completeness Mode)

Для полного анализа всех подписок с детальной диагностикой используйте:

python3 smart_analyzer_final.py --all-subscriptions --limit 50 --top 10 --min-score 3.0 --safe-mode --include-views --with-entities --with-trend --max-retries-per-chat 3 --base-delay-sec 2.0 --global-rpm 30 --probe-limit 5 --max-chats-per-run 0

Назначение каждого флага:
--all-subscriptions: анализировать все доступные подписки (каналы и супергруппы)
--limit 50: запрашивать до 50 сообщений из каждого канала (проверенная настройка без FloodWait)
--top 10: показывать топ-10 постов по каждому каналу
--min-score 3.0: порог для метрики активных постов (ниже больше результатов)
--safe-mode: продолжать выполнение при ошибках отдельных каналов
--include-views: включать вклад просмотров в скоринг
--with-entities: добавлять извлечение сущностей в отчет
--with-trend: добавлять расчет тренда тем относительно прошлого запуска
--max-retries-per-chat 3: повторы при FloodWait временных сбоях (проверенная настройка)
--base-delay-sec 2.0: базовая задержка между запросами (снижает FloodWait — проверено на 42 каналах)
--global-rpm 30: глобальный лимит 30 req/min для всего прогона
--probe-limit 5: пробная фаза с 5 сообщениями перед полным fetch
--max-chats-per-run 0: без ограничения количества чатов за запуск

Успешное выполнение (2026-05-10): Все 42 канала обработаны со статусом status=ok, retries=0, flood_wait_count=0. Параметр --base-delay-sec 2.0 работает стабильно без FloodWait при --global-rpm 30.

## Диагностика причин недоступности

Скрипт автоматически классифицирует проблемы по типам:

| Статус | Причина | Решение |
|--------|---------|---------|
| `ok` | Канал доступен, посты получены | — |
| `floodwait_exhausted` | API лимит (слишком частые запросы) | Увеличить `--base-delay-sec`, уменьшить `--global-rpm` |
| `partial_probe_only` | FloodWait во время полного fetch | Ограничить `--limit`, увеличить задержки |
| `private_or_forbidden` | Канал приватный или доступ запрещён | Проверить авторизацию в Telegram |
| `username_not_occupied` | Username не занят (канал удалён/переименован) | Обновить список каналов |
| `empty` | Канал без сообщений | Увеличить `--limit`, уменьшить `--max-age-hours` |
| `empty_after_filter` | Посты отфильтрованы по возрасту | Уменьшить `--max-age-hours` |
| `fatal_error` | Критическая ошибка API/сети | Проверить токены, подключение к Telegram |

**Метрики в отчёте:**
- `processed_total`: общее количество каналов
- `success_count`: успешно обработанные каналы
- `floodwait_count`: каналы с FloodWait
- `private_count`: приватные/запрещённые каналы
- `empty_count`: пустые каналы
- `fatal_count`: критические ошибки

**Формат диагностического вывода:**
```
📈 Диагностика выполнения:
- processed_total: <кол-во>
- success_count: <кол-во>
- floodwait_count: <кол-во>
- private_count: <кол-во>
- empty_count: <кол-во>
- empty_fetch_count: <кол-во>
- empty_after_filter_count: <кол-во>
- fatal_count: <кол-во>

🧾 Причины по чатам:
- @username: status=ok, retries=0, flood_wait_count=0, last_error=
```

**Интерпретация статусов:**
| Статус | Значение |
|--------|----------|
| `status=ok` | Канал доступен, посты получены |
| `floodwait_exhausted` | API лимит (слишком частые запросы) |
| `private_or_forbidden` | Канал приватный или доступ запрещён |
| `empty` | Канал без сообщений |
| `fatal_error` | Критическая ошибка API/сети |

**Пример успешного выполнения (2026-05-10):** Все 42 канала со статусом `status=ok, retries=0, flood_wait_count=0`.

## Автоматизация cron

```bash
# Оперативный мониторинг: каждые 12 часов, только посты за последние 12 часов
0 */12 * * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --max-age-hours 12 >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1

# Суточный дайджест: раз в сутки, посты за последние 24 часа
0 6 * * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --max-age-hours 24 >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1

# Исторический анализ: раз в неделю без ограничений
0 9 * * 0 cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --with-trend >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1

# Режим максимальной полноты: раз в месяц, полный анализ всех подписок
0 3 1 * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --all-subscriptions --safe-mode --with-entities --with-trend >> /home/maksim/.hermes/logs/tg_analyzer_full.log 2>&1
```

## Автоматизация cron

```bash
# Оперативный мониторинг: каждые 12 часов, только посты за последние 12 часов
0 */12 * * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --max-age-hours 12 >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1

# Суточный дайджест: раз в сутки, посты за последние 24 часа
0 6 * * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --max-age-hours 24 >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1

# Исторический анализ: раз в неделю без ограничений
0 9 * * 0 cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --with-trend >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1
```

## Надёжность

- FloodWait обрабатывается с ожиданием и повтором.
- Ошибки приватных/недоступных каналов не останавливают общий прогон в safe mode.
- Клиент создаётся и закрывается один раз в рамках запуска.
- Прямые ссылки на пост формируются как `https://t.me/<username>/<message_id>`, иначе выводится `недоступна`.
- При фильтрации по времени: если пост не имеет поля `date`, возраст считается бесконечным (пропускается).

## Формат отчёта

- Показывается только название канала.
- Для каждого поста в топе:
  - номер, дата, оценка (цифра с эмодзи);
  - краткий текст;
  - ссылка "🔗 Смотреть: <url>".
- Общие характеристики канала (например, число участников) не выводятся.

## 📚 Дополнительные материалы

- **Production setup**: `references/session_production_setup_2026-05-09.md` — фактическая конфигурация в production, включая пути к сессиям, отчётам и активные cron-задачи.

## Тестирование

```bash
python3 -m unittest discover -s tests -v
```

## Автоматизация cron

```bash
# каждые 12 часов, только посты за последние 12 часов
0 */12 * * * cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor && python3 smart_analyzer_final.py --safe-mode --max-age-hours 12 >> /home/maksim/.hermes/logs/tg_analyzer.log 2>&1
```