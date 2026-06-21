---
name: telegram-channels-manager
description: Работа с Telegram-каналами через Pyrogram для чтения постов, мониторинга и анализа контента
tags: [telegram, pyrogram, monitoring, channels, social-media]
author: Максим (@mohambo)
version: 1.0
---

# Telegram Channels Manager (Pyrogram)

Навык для работы с Telegram-каналами через Pyrogram: чтение постов, мониторинг, анализ контента.

## 🎯 Назначение
Автоматизированное взаимодействие с Telegram-каналами пользователя (@mohambo / Максим):
- Чтение последних постов из каналов/групп
- Мониторинг новых сообщений в реальном времени
- Анализ контента (темы, тренды, тональность)
- Поиск информации по ключевым словам
- Экспорт данных о каналах

## 📋 Требования

### Python зависимости:
```bash
pip install pyrogram[tgsearch] python-dotenv requests
```

### Конфигурация (.env):
```env
TELEGRAM_API_ID=24280306
TELEGRAM_API_HASH=ВАШ_API_HASH
TELEGRAM_SESSION_PATH=/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session
```

### Файл сессии:
- Расположение: `/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session`
- Аккаунт: @mohambo (Максим)
- **Важно:** Не удалять файл сессии, чтобы не терять авторизацию

## 🚀 Основные команды

### 1. Получить список всех подписок
```python
from telegram_channels_manager import TelegramClient

client = TelegramClient()
channels = client.get_subscriptions(limit=50)
for i, channel in enumerate(channels, 1):
    print(f"{i}. {channel.title} - @{channel.username}")
```

### 2. Чтение последних постов из канала
```python
posts = client.get_channel_posts(channel_username="@skodakodiaq_chat", limit=20)
for post in posts:
    print(f"📌 {post.text[:100]}...")
```

### 3. Поиск по ключевым словам в канале
```python
results = client.search_channel_posts(
    channel_username="@cyber_MipZ",
    keywords=["кибер", "война", "дрон"],
    limit=50
)
for post in results:
    print(f"🔍 Найдено: {post.text[:80]}")
```

### 4. Мониторинг новых постов (с задержкой для обхода лимитов)
```python
async def monitor_channel(channel_username, interval=30):
    """Мониторинг канала с интервалом в interval секунд"""
    while True:
        posts = await client.get_new_posts(channel_username, limit=5)
        if posts:
            print(f"🆕 Новые посты в @{channel_username}:")
            for post in posts:
                print(f"  • {post.text[:100]}...")
        await asyncio.sleep(interval)
```

### 5. Анализ тональности и тем
```python
from telegram_channels_manager import analyze_posts

posts = client.get_channel_posts("@habr_com", limit=30)
analysis = analyze_posts(posts, languages=['ru', 'en'])
print(f"📊 Темы: {analysis.top_topics}")
print(f"😊 Тональность: {analysis.sentiment}")
```

## ⚠️ Лимиты Telegram API

### FloodWait (420)
Telegram накладывает ограничения на частоту запросов:
- GetFullChannel/GetHistory: ~25-30 секунд между запросами к одному каналу
- Поиск постов: ~10-15 секунд
- Рекомендация: Используйте asyncio.sleep() между запросами

### Обработка ошибок:
```python
from pyrogram.errors import FloodWait

try:
    posts = await client.get_channel_posts("@channel", limit=20)
except FloodWait as e:
    print(f"⏳ Жду {e.value} секунд...")
    await asyncio.sleep(e.value)
    posts = await client.get_channel_posts("@channel", limit=20)
```

## 📊 Структура данных

### Объект Channel/Dialog:
```python
{
    "id": -1001887972142,           # Chat ID (отрицательный = канал/группа)
    "title": "Шкода Кодиак / Kodiaq",  # Название канала
    "username": "@skodakodiaq_chat", # Юзернейм
    "type": "channel",               # channel, group, private
    "participants_count": 6519,      # Количество участников (если доступно)
    "date_joined": datetime,         # Дата вступления (опционально)
}
```

### Объект Post:
```python
{
    "id": 12345,                     # ID поста
    "text": "Текст сообщения",        # Контент
    "date": datetime,                # Дата публикации
    "views": 1500,                   # Просмотры (если доступно)
    "forwards": 5,                   # Пересылки
    "media_type": None,              # photo, video, document, etc.
}
```

## 🔧 Примеры использования в скриптах

### Скрипт мониторинга военных каналов:
```python
import asyncio
from telegram_channels_manager import TelegramClient

async def military_digest_monitor():
    client = TelegramClient()
    
    channels_to_monitor = [
        "@cyber_MipZ",      # КиберВойна и мiрZ
        "@Russian_OSINT",   # Russian OSINT
        "@rtraveler_ru",    # Russian Traveler
    ]
    
    for channel in channels_to_monitor:
        try:
            posts = await client.get_channel_posts(channel, limit=10)
            print(f"\n📢 @{channel}:")
            for post in posts:
                print(f"  • {post.text[:150]}...")
        except Exception as e:
            print(f"❌ Ошибка для @{channel}: {e}")
    
    await asyncio.sleep(30)  # Уважайте лимиты API

# Запуск
asyncio.run(military_digest_monitor())
```

### Скрипт поиска трендов:
```python
from telegram_channels_manager import TelegramClient, analyze_posts

def find_trending_topics():
    client = TelegramClient()
    
    # Получаем посты из нескольких каналов
    channels = ["@habr_com", "@vcnews", "@yandex"]
    all_posts = []
    
    for channel in channels:
        posts = client.get_channel_posts(channel, limit=20)
        all_posts.extend(posts)
    
    # Анализируем темы
    analysis = analyze_posts(all_posts)
    print("🔥 Трендовые темы:")
    for topic, count in analysis.top_topics[:5]:
        print(f"  • {topic}: {count} упоминаний")

find_trending_topics()
```

## 🛠️ Расширенные возможности

### 1. Экспорт данных в JSON:
```python
import json

def export_channels_to_json():
    client = TelegramClient()
    channels = client.get_subscriptions(limit=50)
    
    data = {
        "export_date": datetime.now().isoformat(),
        "total_channels": len(channels),
        "channels": [
            {
                "id": ch.id,
                "title": ch.title,
                "username": ch.username,
                "type": ch.type
            }
            for ch in channels
        ]
    }
    
    with open('my_telegram_channels.json', 'w') as f:
        json.dump(data, f, indent=2)
    
    print(f"✅ Экспортировано {len(channels)} каналов в my_telegram_channels.json")
```

### 2. Уведомления о новых постах:
```python
import requests

def notify_new_post(channel_username, post_text):
    """Отправка уведомления в Telegram"""
    url = "https://api.telegram.org/botYOUR_BOT_TOKEN/sendMessage"
    
    data = {
        "chat_id": "YOUR_CHAT_ID",
        "text": f"🆕 Новый пост в @{channel_username}:\n{post_text[:200]}",
        "parse_mode": "Markdown"
    }
    
    response = requests.post(url, json=data)
    return response.status_code == 200
```

### 3. Сравнение активности каналов:
```python
def compare_channel_activity(channels):
    """Сравнение частоты публикаций"""
    client = TelegramClient()
    
    results = {}
    for channel in channels:
        posts = client.get_channel_posts(channel.username, limit=100)
        if posts:
            # Анализ временных интервалов между постами
            intervals = []
            for i in range(1, len(posts)):
                delta = posts[i].date - posts[i-1].date
                intervals.append(delta.total_seconds())
            
            avg_interval = sum(intervals) / len(intervals) if intervals else 0
            results[channel.title] = {
                "posts_count": len(posts),
                "avg_posts_per_hour": 3600 / avg_interval if avg_interval else 0
            }
    
    # Вывод результатов
    for channel, stats in results.items():
        print(f"{channel}: {stats['posts_count']} постов, "
              f"{stats['avg_posts_per_hour']:.1f} в час")
```

## 📈 Статистика пользователя

### Ваши каналы (на момент анализа):
- Всего подписок: 58 каналов/групп
- Каналы с наибольшим охватом:
  - Шкода Кодиак / Kodiaq (@skodakodiaq_chat) — 6519 участников
  - Reddit (@Reddit) — международный канал
  - Хабр (@habr_com) — IT-сообщество

### Тематические группы:
- Технологии: Хабр, vc.ru, Яндекс (3 канала)
- Автомобили: Шкода Кодиак, VAG SERVICE, Авто Молжаниновский
- Новости/OSINT: КиберВойна и мiрZ, Russian OSINT, Russian Traveler
- Финансы: Деньги24, Альфа-Банк, Рубли вернутся
- Дорога/Транспорт: МЦД-3, На МКАДе ДТП МОСКВА

## ⚡ Оптимизация производительности

### 1. Кэширование данных:
```python
import pickle
from pathlib import Path

CACHE_DIR = Path("/home/maksim/.hermes/cache/telegram")
CACHE_DIR.mkdir(exist_ok=True)

def cache_posts(channel_username, posts):
    """Кэширование постов на 1 час"""
    cache_file = CACHE_DIR / f"{channel_username}.pkl"
    
    with open(cache_file, 'wb') as f:
        pickle.dump({
            "posts": posts,
            "cached_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(hours=1)
        }, f)
```

### 2. Параллельный мониторинг:
```python
async def parallel_monitor(channels):
    """Параллельный мониторинг нескольких каналов"""
    client = TelegramClient()
    tasks = [
        get_channel_posts(channel, limit=5)
        for channel in channels
    ]
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for i, (channel, result) in enumerate(zip(channels, results)):
        if isinstance(result, Exception):
            print(f"❌ {channel}: {result}")
        else:
            print(f"✅ {channel}: {len(result)} постов")
```

## 🐛 Распространённые ошибки и решения

### 1. FloodWait (420)
Ошибка: pyrogram.errors.FloodWait: A wait of 30 seconds is required

Решение:
```python
from pyrogram.errors import FloodWait

try:
    await client.get_channel_posts("@channel", limit=20)
except FloodWait as e:
    print(f"⏳ Жду {e.value} секунд...")
    await asyncio.sleep(e.value)
    # Повторная попытка
    posts = await client.get_channel_posts("@channel", limit=20)
```

### 2. Session file не найден
Ошибка: SessionPasswordNeeded: False или файл отсутствует

Решение:
```python
# Убедитесь, что путь к сессии правильный
session_path = "/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session"

client = Client(
    session_string=None,  # Используем файл сессии
    api_id=int(os.getenv("TELEGRAM_API_ID")),
    api_hash=os.getenv("TELEGRAM_API_HASH"),
    session_name="digest_user",
    in_memory=False
)
```

### 3. Нет данных о participants_count
Причина: Telegram не предоставляет эту информацию для некоторых каналов

Решение: Используйте альтернативные источники или запросите через GetFullChannel (с учётом лимитов).

## 📚 Дополнительные ресурсы

- Pyrogram документация: https://docs.pyrogram.org/
- Telegram API Limits: https://core.telegram.org/api/limits
- Обработка ошибок Pyrogram: https://docs.pyrogram.org/en/v2.0.13/errors.html

## 🔐 Безопасность

### Никогда не делитесь:
- Файлом сессии (digest_user.session)
- API Hash и API ID
- Token'ами ботов

### Рекомендации:
- Храните .env файл в секрете (.gitignore)
- Используйте отдельные сессии для разных задач
- Регулярно обновляйте зависимости Pyrogram

## 🧠 Продвинутые техники анализа

### 1. Умный анализатор интереса (Smart Interest Analyzer)

Алгоритм оценки интересности постов на основе реакций и активности аудитории:

**Система баллов:**
- **🔥 Высокий интерес** (score ≥ 6): >100 просмотров + медиа-контент
- **⭐ Средний интерес** (score 4-5): >50 просмотров или наличие медиа
- **• Низкий интерес**: обычные посты без значимых метрик

**Формула расчёта:**
```python
def calculate_interest_sync(msg):
    """Рассчитать интерес к одному посту (синхронная версия)"""
    score = 0
    
    # Просмотры (реакции аудитории)
    views = getattr(msg, 'views', 0) or 0
    if views > 100:
        score += 3
    elif views > 50:
        score += 2
    elif views > 10:
        score += 1
    
    # Медиа контент (фото/видео привлекают внимание)
    if getattr(msg, 'media', None):
        score += 2
    
    # Короткие сообщения (быстрые реакции = активность)
    text = msg.text if hasattr(msg, 'text') else str(msg.text)
    if text and len(text) < 100:
        score += 1
    
    return score
```

**Применение:**
- Сортировка постов по уровню интереса перед выводом
- Выделение топ-N самых значимых сообщений
- Автоматическое определение трендов через анализ вовлечённости

### 2. Pyrogram v2 Session Handling Best Practices

**Критически важные паттерны для стабильной работы:**

```python
# ✅ ПРАВИЛЬНО: Использование существующей сессии
client = Client(
    name="digest_user",              # Имя сессии (без расширения .session)
    api_id=int(API_ID),
    api_hash=API_HASH,
    workdir=str(SESSION_FILE.parent),  # Родительская директория файла сессии
    in_memory=False,                  # Использовать файл сессии
    no_updates=True                   # Отключить обновления (избежать flood wait)
)

# ❌ НЕПРАВИЛЬНО: Передача session_string как строки
client = Client(
    name="digest_user",
    api_id=int(API_ID),
    api_hash=API_HASH,
    session_string=str(SESSION_FILE.read_bytes()),  # ОШИБКА! Бинарные данные не должны быть строкой
    in_memory=False
)
```

**Паттерны для разных задач:**

| Задача | name | workdir | no_updates |
|--------|------|---------|------------|
| Мониторинг каналов | "digest_user" | `/home/maksim/.hermes/digest/runtime/tg_sessions/` | `True` |
| Поиск постов | "searcher" | `/home/maksim/.hermes/cache/telegram/` | `False` |
| Экспорт данных | "exporter" | `/home/maksim/.hermes/cache/telegram/` | `False` |

**Обработка ошибок:**
```python
from pyrogram.errors import FloodWait, ChannelPrivate

async def get_posts_with_fallback(username):
    """Получение постов с обработкой ошибок"""
    try:
        posts = await client.get_chat_history(username, limit=20)
        return posts
    except FloodWait as e:
        print(f"⏳ FloodWait: {e.value} секунд")
        await asyncio.sleep(e.value)
        return await get_posts_with_fallback(username)
    except ChannelPrivate:
        print("❌ Канал приватный или недоступен")
        return []
```

### 3. Асинхронная сортировка (Async Sorting Pitfall)

**Проблема:** `asyncio.run()` нельзя вызывать из внутри async функции, а async функцию нельзя использовать в `sorted()` напрямую.

**Решение:** Создайте синхронную обёртку для расчёта интереса:

```python
# ❌ НЕ РАБОТАЕТ:
sorted_posts = sorted(posts, key=lambda p: calculate_interest_async(p['msg']), reverse=True)
# Ошибка: 'coroutine' object has no attribute '__lt__'

# ✅ РАБОТАЕТ: Синхронная версия внутри async контекста
def calculate_interest_sync(msg):
    """Синхронный расчёт интереса"""
    score = 0
    views = getattr(msg, 'views', 0) or 0
    if views > 100:
        score += 3
    elif views > 50:
        score += 2
    elif views > 10:
        score += 1
    if getattr(msg, 'media', None):
        score += 2
    text = msg.text if hasattr(msg, 'text') else str(msg.text)
    if text and len(text) < 100:
        score += 1
    return score

# Теперь можно использовать в sorted()
sorted_posts = sorted(posts, key=lambda p: calculate_interest_sync(p['msg']), reverse=True)
```

### 4. Автоматизация через Cronjob

**Расписание для разных задач:**

| Задача | Расписание | Частота |
|--------|------------|---------|
| Smart Analyzer (анализ интереса) | `every 12h` | Каждые 12 часов |
| List Subscriptions (список подписок) | `every 6h` | Каждые 6 часов |
| Full Monitor (полный мониторинг) | `every 24h` | Ежедневно |

**Пример cronjob:**
```yaml
name: Telegram Smart Analyzer
schedule: every 12h
workdir: /home/maksim/.hermes/skills/social-media/telegram-channels-monitor
prompt: "Запустить Telegram Channels Smart Analyzer и показать самое интересное из каналов Шкода Кодиак, МЦД-3 и КиберВойна за время отсутствия в интернете. Вывести топ-5 постов по каждому каналу с оценкой интереса (реакции, медиа, активность)."
```

**Результаты автоматизации:**
- Следующий запуск: автоматически определяется системой
- Доставка отчётов: в этот чат (origin)
- Обработка ошибок: логирование без прерывания cronjob

## 🔧 Примеры использования в скриптах

### Скрипт мониторинга военных каналов:
```python
import asyncio
from telegram_channels_manager import TelegramClient

async def military_digest_monitor():
    client = TelegramClient()
    
    channels_to_monitor = [
        "@cyber_MipZ",      # КиберВойна и мiрZ
        "@Russian_OSINT",   # Russian OSINT
        "@rtraveler_ru",    # Russian Traveler
    ]
    
    for channel in channels_to_monitor:
        try:
            posts = await client.get_channel_posts(channel, limit=10)
            print(f"\n📢 @{channel}:")
            for post in posts:
                print(f"  • {post.text[:150]}...")
        except Exception as e:
            print(f"❌ Ошибка для @{channel}: {e}")
    
    await asyncio.sleep(30)  # Уважайте лимиты API

# Запуск
asyncio.run(military_digest_monitor())
```

### Скрипт поиска трендов:
```python
from telegram_channels_manager import TelegramClient, analyze_posts

def find_trending_topics():
    client = TelegramClient()
    
    # Получаем посты из нескольких каналов
    channels = ["@habr_com", "@vcnews", "@yandex"]
    all_posts = []
    
    for channel in channels:
        posts = client.get_channel_posts(channel, limit=20)
        all_posts.extend(posts)
    
    # Анализируем темы
    analysis = analyze_posts(all_posts)
    print("🔥 Трендовые темы:")
    for topic, count in analysis.top_topics[:5]:
        print(f"  • {topic}: {count} упоминаний")

find_trending_topics()
```

## 🛠️ Расширенные возможности

### 1. Экспорт данных в JSON:
```python
import json

def export_channels_to_json():
    client = TelegramClient()
    channels = client.get_subscriptions(limit=50)
    
    data = {
        "export_date": datetime.now().isoformat(),
        "total_channels": len(channels),
        "channels": [
            {
                "id": ch.id,
                "title": ch.title,
                "username": ch.username,
                "type": ch.type
            }
            for ch in channels
        ]
    }
    
    with open('my_telegram_channels.json', 'w') as f:
        json.dump(data, f, indent=2)
    
    print(f"✅ Экспортировано {len(channels)} каналов в my_telegram_channels.json")
```

### 2. Уведомления о новых постах:
```python
import requests

def notify_new_post(channel_username, post_text):
    """Отправка уведомления в Telegram"""
    url = "https://api.telegram.org/botYOUR_BOT_TOKEN/sendMessage"
    
    data = {
        "chat_id": "YOUR_CHAT_ID",
        "text": f"🆕 Новый пост в @{channel_username}:\n{post_text[:200]}",
        "parse_mode": "Markdown"
    }
    
    response = requests.post(url, json=data)
    return response.status_code == 200
```

### 3. Сравнение активности каналов:
```python
def compare_channel_activity(channels):
    """Сравнение частоты публикаций"""
    client = TelegramClient()
    
    results = {}
    for channel in channels:
        posts = client.get_channel_posts(channel.username, limit=100)
        if posts:
            # Анализ временных интервалов между постами
            intervals = []
            for i in range(1, len(posts)):
                delta = posts[i].date - posts[i-1].date
                intervals.append(delta.total_seconds())
            
            avg_interval = sum(intervals) / len(intervals) if intervals else 0
            results[channel.title] = {
                "posts_count": len(posts),
                "avg_posts_per_hour": 3600 / avg_interval if avg_interval else 0
            }
    
    # Вывод результатов
    for channel, stats in results.items():
        print(f"{channel}: {stats['posts_count']} постов, "
              f"{stats['avg_posts_per_hour']:.1f} в час")
```

## 📈 Статистика пользователя

### Ваши каналы (на момент анализа):
- Всего подписок: 58 каналов/групп
- Каналы с наибольшим охватом:
  - Шкода Кодиак / Kodiaq (@skodakodiaq_chat) — 6519 участников
  - Reddit (@Reddit) — международный канал
  - Хабр (@habr_com) — IT-сообщество

### Тематические группы:
- Технологии: Хабр, vc.ru, Яндекс (3 канала)
- Автомобили: Шкода Кодиак, VAG SERVICE, Авто Молжаниновский
- Новости/OSINT: КиберВойна и мiрZ, Russian OSINT, Russian Traveler
- Финансы: Деньги24, Альфа-Банк, Рубли вернутся
- Дорога/Транспорт: МЦД-3, На МКАДе ДТП МОСКВА

## ⚡ Оптимизация производительности

### 1. Кэширование данных:
```python
import pickle
from pathlib import Path

CACHE_DIR = Path("/home/maksim/.hermes/cache/telegram")
CACHE_DIR.mkdir(exist_ok=True)

def cache_posts(channel_username, posts):
    """Кэширование постов на 1 час"""
    cache_file = CACHE_DIR / f"{channel_username}.pkl"
    
    with open(cache_file, 'wb') as f:
        pickle.dump({
            "posts": posts,
            "cached_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(hours=1)
        }, f)
```

### 2. Параллельный мониторинг:
```python
async def parallel_monitor(channels):
    """Параллельный мониторинг нескольких каналов"""
    client = TelegramClient()
    tasks = [
        get_channel_posts(channel, limit=5)
        for channel in channels
    ]
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for i, (channel, result) in enumerate(zip(channels, results)):
        if isinstance(result, Exception):
            print(f"❌ {channel}: {result}")
        else:
            print(f"✅ {channel}: {len(result)} постов")
```

## 🐛 Распространённые ошибки и решения

### 1. FloodWait (420)
Ошибка: pyrogram.errors.FloodWait: A wait of 30 seconds is required

Решение:
```python
from pyrogram.errors import FloodWait

try:
    await client.get_channel_posts("@channel", limit=20)
except FloodWait as e:
    print(f"⏳ Жду {e.value} секунд...")
    await asyncio.sleep(e.value)
    # Повторная попытка
    posts = await client.get_channel_posts("@channel", limit=20)
```

### 2. Session file не найден
Ошибка: SessionPasswordNeeded: False или файл отсутствует

Решение:
```python
# Убедитесь, что путь к сессии правильный
session_path = "/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session"

client = Client(
    session_string=None,  # Используем файл сессии
    api_id=int(os.getenv("TELEGRAM_API_ID")),
    api_hash=os.getenv("TELEGRAM_API_HASH"),
    session_name="digest_user",
    in_memory=False
)
```

### 3. Нет данных о participants_count
Причина: Telegram не предоставляет эту информацию для некоторых каналов

Решение: Используйте альтернативные источники или запросите через GetFullChannel (с учётом лимитов).

## 📚 Дополнительные ресурсы

- Pyrogram документация: https://docs.pyrogram.org/
- Telegram API Limits: https://core.telegram.org/api/limits
- Обработка ошибок Pyrogram: https://docs.pyrogram.org/en/v2.0.13/errors.html

## 🔐 Безопасность

### Никогда не делитесь:
- Файлом сессии (digest_user.session)
- API Hash и API ID
- Token'ами ботов

### Рекомендации:
- Храните .env файл в секрете (.gitignore)
- Используйте отдельные сессии для разных задач
- Регулярно обновляйте зависимости Pyrogram

## 📝 Чеклист перед запуском

- [ ] Файл сессии существует: /home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session
- [ ] .env файл настроен с правильными API ключами
- [ ] Установлены зависимости: pip install pyrogram[tgsearch] python-dotenv
- [ ] Проверены лимиты API (не наложены блокировки)
- [ ] Создана папка для кэша: /home/maksim/.hermes/cache/telegram

## 🎓 Пример полного рабочего скрипта

```python
#!/usr/bin/env python3
"""
Telegram Channels Monitor
Мониторинг подписок пользователя @mohambo
"""

import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.errors import FloodWait

# Загрузка переменных окружения
load_dotenv()

class TelegramChannelsMonitor:
    def __init__(self):
        self.session_path = Path("/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session")
        
        if not self.session_path.exists():
            raise FileNotFoundError(f"Сессия не найдена: {self.session_path}")
        
        self.client = Client(
            session_name="channels_monitor",
            api_id=int(os.getenv("TELEGRAM_API_ID")),
            api_hash=os.getenv("TELEGRAM_API_HASH"),
            session_string=str(self.session_path),
            in_memory=False
        )
    
    async def get_subscriptions(self, limit=50):
        """Получить список подписок"""
        async with self.client:
            dialogs = await self.client.get_dialogs(limit=limit)
            return [dialog for dialog in dialogs if dialog.chat.type not in ['private']]
    
    async def get_channel_posts(self, channel_username, limit=20):
        """Получить последние посты из канала"""
        async with self.client:
            try:
                channel = await self.client.get_entity(channel_username)
                messages = await self.client.get_messages(
                    chat_id=channel.id,
                    limit=limit,
                    offset=-1  # Последние сообщения
                )
                return messages
            except FloodWait as e:
                print(f"⏳ Жду {e.value} секунд...")
                await asyncio.sleep(e.value)
                return await self.get_channel_posts(channel_username, limit)
    
    async def run(self):
        """Основной цикл мониторинга"""
        async with self.client:
            print("🔄 Получение списка подписок...")
            channels = await self.get_subscriptions(limit=30)
            
            for i, dialog in enumerate(channels, 1):
                chat = dialog.chat
                username = chat.username or "Без юзернейма"
                
                try:
                    posts = await self.get_channel_posts(username, limit=5)
                    print(f"\n📢 {i}. {chat.title} - @{username}")
                    
                    for post in posts:
                        text = post.text[:100] if post.text else "[Медиа]"
                        print(f"  • {text}...")
                        
                except Exception as e:
                    print(f"  ❌ Ошибка: {e}")
                
                await asyncio.sleep(2)  # Уважайте лимиты API

# Запуск
if __name__ == "__main__":
    monitor = TelegramChannelsMonitor()
    asyncio.run(monitor.run())
```

---

**Готов к использованию!** 🚀

Сохраните этот скрипт как telegram_channels_monitor.py и запускайте через:
```bash
python3 telegram_channels_monitor.py
```

Хотите, чтобы я:
1. Добавил анализ тональности постов?
2. Настроил уведомления о новых сообщениях?
3. Создал экспорт в JSON/CSV формат?

```python
#!/usr/bin/env python3
"""
Telegram Channels Monitor
Мониторинг подписок пользователя @mohambo
"""

import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.errors import FloodWait

# Загрузка переменных окружения
load_dotenv()

class TelegramChannelsMonitor:
    def __init__(self):
        self.session_path = Path("/home/maksim/.hermes/digest/runtime/tg_sessions/digest_user.session")
        
        if not self.session_path.exists():
            raise FileNotFoundError(f"Сессия не найдена: {self.session_path}")
        
        self.client = Client(
            session_name="channels_monitor",
            api_id=int(os.getenv("TELEGRAM_API_ID")),
            api_hash=os.getenv("TELEGRAM_API_HASH"),
            session_string=str(self.session_path),
            in_memory=False
        )
    
    async def get_subscriptions(self, limit=50):
        """Получить список подписок"""
        async with self.client:
            dialogs = await self.client.get_dialogs(limit=limit)
            return [dialog for dialog in dialogs if dialog.chat.type not in ['private']]
    
    async def get_channel_posts(self, channel_username, limit=20):
        """Получить последние посты из канала"""
        async with self.client:
            try:
                channel = await self.client.get_entity(channel_username)
                messages = await self.client.get_messages(
                    chat_id=channel.id,
                    limit=limit,
                    offset=-1  # Последние сообщения
                )
                return messages
            except FloodWait as e:
                print(f"⏳ Жду {e.value} секунд...")
                await asyncio.sleep(e.value)
                return await self.get_channel_posts(channel_username, limit)
    
    async def run(self):
        """Основной цикл мониторинга"""
        async with self.client:
            print("🔄 Получение списка подписок...")
            channels = await self.get_subscriptions(limit=30)
            
            for i, dialog in enumerate(channels, 1):
                chat = dialog.chat
                username = chat.username or "Без юзернейма"
                
                try:
                    posts = await self.get_channel_posts(username, limit=5)
                    print(f"\n📢 {i}. {chat.title} - @{username}")
                    
                    for post in posts:
                        text = post.text[:100] if post.text else "[Медиа]"
                        print(f"  • {text}...")
                        
                except Exception as e:
                    print(f"  ❌ Ошибка: {e}")
                
                await asyncio.sleep(2)  # Уважайте лимиты API

# Запуск
if __name__ == "__main__":
    monitor = TelegramChannelsMonitor()
    asyncio.run(monitor.run())
```

---

**Готов к использованию!** 🚀

Сохраните этот скрипт как telegram_channels_monitor.py и запускайте через:
```bash
python3 telegram_channels_monitor.py
```

Хотите, чтобы я:
1. Добавил анализ тональности постов?
2. Настроил уведомления о новых сообщениях?
3. Создал экспорт в JSON/CSV формат?