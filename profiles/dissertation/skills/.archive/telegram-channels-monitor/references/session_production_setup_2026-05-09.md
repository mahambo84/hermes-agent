# Telegram Channels Monitor — Production Setup (2026-05-09)

## Фактическая конфигурация в production

### 📁 Путь к скрипту
```
/home/maksim/.hermes/skills/social-media/telegram-channels-monitor/
```

### 📂 Структура директории
```
telegram-channels-monitor/
├── smart_analyzer_final.py    # Main runner (production)
├── config.py                  # CLI и конфигурация
├── client.py                  # Lifecycle клиента Telegram
├── collector.py               # Сбор каналов и сообщений
├── scoring.py                 # Скоринг v3
├── report.py                  # Генерация отчётов
├── tests/                     # Unit-тесты
└── legacy/                    # Архив старых версий
```

### 🔐 Переменные окружения (production)

**Файл**: `~/.hermes/digest/.env`
```bash
TELEGRAM_API_ID=24280306
TELEGRAM_API_HASH=<REDACTED>
```

**Важно**: 
- Переменные берутся из `.env`, а не из прямых `export` команд
- Файл `.env` должен быть в `.gitignore`
- При отсутствии ключей: `AttributeError: module 'telegram' has no attribute 'client'`

### 📝 Файлы сессий Telegram

**Основная сессия для мониторинга**:
```
/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session
```

**НЕ ИСПОЛЬЗУЕТСЯ**: `telegram_channels_monitor.session` (документация устарела)

### 📊 Отчёты и логирование

**Путь к отчётам**:
```
/home/maksim/.hermes/digest/runtime/
├── telegram_channels_monitor_full_report_maksim.md    # Полный отчёт
├── telegram_channels_monitor_report_YYYYMMDD_HHMMSS.md # Даты запуска
└── topic_trends.json                                   # Статистика по темам
```

**Логирование**:
```
/home/maksim/.hermes/logs/tg_analyzer.log
```

### ⏰ Cron-задачи (активные)

Два анализатора работают параллельно:

1. **Telegram Channels Monitor** — каждые 6 часов
2. **Telegram Smart Analyzer** — каждые 12 часов

**Последние запуски**:
- `telegram_channels_monitor_report_20260509_092935.md` (09:33)
- Full report для пользователя (сегодня 09:33)

### 🎯 Военные/политические каналы в подписке

| Канал | Username | Тип контента | Активность |
|-------|----------|--------------|------------|
| Мэйдэй. Хроника пикирования | @mayday_7700 | OSINT, авиация, военные | Высокая |
| На МКАДе ДТП МОСКВА | @namkade1 | Дорожная информация, инциденты | Очень высокая |
| Echelon Eyes | @EchelonEyes | IT-безопасность, технологии | Средняя |

### 📈 Статистика по темам (все каналы)

```
Прочее:        2,003 (45%)
Технологии:    1,051 (24%)
Авто:          311 (7%)
Транспорт:      88 (2%)
Финансы:       74 (2%)
Политика:      50 (1%)
Безопасность:  20 (<1%)
```

### 🚀 Ручной запуск анализа

**Оперативный мониторинг** (последние 12 часов):
```bash
cd /home/maksim/.hermes/skills/social-media/telegram-channels-monitor
python3 smart_analyzer_final.py --safe-mode --max-age-hours 12
```

**Суточный дайджест** (последние 24 часа):
```bash
python3 smart_analyzer_final.py --safe-mode --max-age-hours 24
```

**Полный анализ** (без ограничений):
```bash
python3 smart_analyzer_final.py \
  --all-subscriptions \
  --limit 100 \
  --top 10 \
  --min-score 3.0 \
  --safe-mode \
  --include-views \
  --with-entities \
  --with-trend
```

### 🛠 Диагностика проблем

**Отсутствуют API ключи**:
```bash
# Проверка переменных
env | grep TELEGRAM_API

# Если пусто — настройте в .env
echo "TELEGRAM_API_ID=24280306" >> ~/.hermes/digest/.env
echo "TELEGRAM_API_HASH=<ваш_hash>" >> ~/.hermes/digest/.env

# Перезапуск сессии (если нужно)
python3 client.py start
```

**Сессия не найдена**:
```bash
test -f /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session && \
  echo "✅ Сессия существует" || \
  echo "❌ Создаём новую сессию..."
```

### 📞 Контакты и поддержка

- **Навык**: `telegram-channels-monitor` (Hermes Agent)
- **Документация навыка**: `/home/maksim/.hermes/skills/social-media/telegram-channels-monitor/SKILL.md`
- **AGENTS.md**: `/home/maksim/.hermes/digest/AGENTS.md`
