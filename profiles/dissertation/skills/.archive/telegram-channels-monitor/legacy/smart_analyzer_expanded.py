#!/usr/bin/env python3
"""
Telegram Channels Monitor - Расширенная версия
- Все каналы из подписок
- 100 постов на канал
- История тем (теги, ключевые слова)
- Улучшенный скоринг

Использует навык: telegram-channels-monitor
"""

import asyncio
import os
import re
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.errors import FloodWait

# Загрузка переменных окружения
load_dotenv()

API_ID = os.getenv("TELEGRAM_API_ID")
API_HASH = os.getenv("TELEGRAM_API_HASH")
SESSION_FILE = Path.home() / ".hermes" / "digest" / "runtime" / "tg_sessions" / "digest_user.session"

if not API_ID or not API_HASH:
    print("❌ TELEGRAM_API_ID или TELEGRAM_API_HASH не найдены в .env!")
    exit(1)

if not SESSION_FILE.exists():
    print(f"❌ Сессионный файл не найден: {SESSION_FILE}")
    exit(1)

# Глобальный клиент
global_client = None

async def get_client():
    """Получить клиента из существующей сессии"""
    global global_client
    try:
        if global_client is not None:
            return global_client
        
        client = Client(
            name="digest_user",
            api_id=int(API_ID),
            api_hash=API_HASH,
            workdir=str(SESSION_FILE.parent),
            in_memory=False,
            no_updates=True,
        )
        await client.start()
        user = await client.get_me()
        print(f"✅ Вход как: @{user.username} ({user.first_name})")
        global_client = client
        return client
    except Exception as e:
        print(f"❌ Ошибка подключения: {e}")
        return None

async def get_channels():
    """Получить список только каналов"""
    try:
        global global_client
        if global_client is None:
            global_client = await get_client()
        
        channels = []
        
        async for dialog in global_client.get_dialogs(limit=200):
            chat = dialog.chat
            chat_type = str(chat.type).lower()
            
            # Берём только каналы и супергруппы с названием
            if 'channel' in chat_type or (chat_type == 'supergroup' and hasattr(chat, 'title')):
                channels.append({
                    'id': chat.id,
                    'title': chat.title,
                    'username': getattr(chat, 'username', None),
                    'type': chat_type
                })
        
        return channels
    except Exception as e:
        print(f"❌ Ошибка получения каналов: {e}")
        return []

async def get_posts(channel_id, limit=100):
    """Получить посты из канала"""
    try:
        messages_iter = global_client.get_chat_history(channel_id, limit=limit)
        posts = []
        
        async for msg in messages_iter:
            # Пропускаем системные сообщения
            if msg.text is None and not hasattr(msg, 'media'):
                continue
            
            post = {
                'id': msg.id,
                'text': msg.text or "",
                'media': bool(getattr(msg, 'media', None)),
                'views': getattr(msg, 'views', 0),
                'date': msg.date,
                'edited': getattr(msg, 'edited', False)
            }
            posts.append(post)
            
            if len(posts) >= limit:
                break
        
        return posts
    except FloodWait as e:
        print(f"⏳ Ожидание {e.value} сек для канала {channel_id}...")
        await asyncio.sleep(e.value)
        return await get_posts(channel_id, limit)
    except Exception as e:
        print(f"❌ Ошибка получения постов из {channel_id}: {e}")
        return []

def extract_topics(text):
    """Извлечь темы из текста (теги, ключевые слова)"""
    topics = []
    
    # Ищем хештеги
    hashtags = re.findall(r'#\w+', text.lower())
    topics.extend(hashtags)
    
    # Ключевые слова для авто-классификации
    topic_keywords = {
        'авто': ['автомобиль', 'авто', 'машина', 'бензин', 'дизель', 'двигатель', 
                 'подвеска', 'колесо', 'шины', 'ремонт', 'сервис', 'диагностика'],
        'транспорт': ['поезд', 'метро', 'автобус', 'трамвай', 'маршрутка', 'транс-'],
        'военное': ['война', 'армия', 'танк', 'дрон', 'ракета', 'оборона', 'солдат'],
        'технологии': ['телефон', 'смартфон', 'айфон', 'android', 'программа', 'софт'],
        'спорт': ['футбол', 'хоккей', 'баскетбол', 'спорт', 'матч', 'гол'],
        'политика': ['президент', 'министр', 'закон', 'партия', 'выборы', 'госдума'],
        'экономика': ['деньги', 'курс', 'инфляция', 'зарплата', 'бизнес', 'рынок']
    }
    
    text_lower = text.lower()
    for category, keywords in topic_keywords.items():
        for keyword in keywords:
            if keyword in text_lower:
                topics.append(category)
                break
    
    return list(set(topics))[:5]

def calculate_score(post, hours_ago):
    """Расчитать скоринг интересности"""
    score = 0
    
    # Свежесть (60 баллов макс)
    freshness = 60 / (hours_ago + 1)
    score += freshness
    
    # Медиа (20 баллов)
    if post.get('media'):
        score += 20
    
    # Просмотры (до 30 баллов)
    views = post.get('views', 0)
    if views > 0:
        view_score = min(30, views / 10)
        score += view_score
    
    # Активность - короткие сообщения + упоминания (20 баллов)
    text = post.get('text', '') or ''
    word_count = len(text.split())
    if word_count > 0:
        activity = min(20, 40 / word_count)
        score += activity
    
    return round(score, 1)

async def analyze_channel(channel):
    """Проанализировать один канал"""
    channel_id = channel['id']
    title = channel['title'] or "Без названия"
    
    print(f"\n{'='*70}")
    print(f"📌 {title} - @{channel.get('username', 'no-username')}")
    print(f"   👥 Участников: нужно проверить вручную")
    
    try:
        # Получаем посты
        posts = await get_posts(channel_id, limit=100)
        
        if not posts:
            print("   ⚠️ Нет постов или доступ запрещён")
            return None
        
        # Фильтруем системные сообщения
        valid_posts = [p for p in posts if p.get('text') or p.get('media')]
        
        if not valid_posts:
            print("   ⚠️ Только системные сообщения")
            return None
        
        # Считаем время последнего поста
        latest_date = max(p['date'] for p in valid_posts)
        now = datetime.now()
        hours_ago = (now - latest_date).total_seconds() / 3600
        
        # Анализируем посты
        active_posts = []
        all_topics = []
        
        for post in valid_posts:
            score = calculate_score(post, hours_ago)
            topics = extract_topics(post['text'])
            
            if score >= 4:
                active_posts.append({
                    **post,
                    'score': score,
                    'topics': topics
                })
                all_topics.extend(topics)
            
            if len(active_posts) >= 20:
                break
        
        # Группируем темы
        topic_counts = {}
        for topic in all_topics:
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
        
        # Сортируем посты по score
        active_posts.sort(key=lambda x: x['score'], reverse=True)
        
        # Вывод результатов
        print(f"\n   🔥 Топ-5 самых интересных постов:")
        print("   " + "-" * 68)
        
        for i, post in enumerate(active_posts[:5], 1):
            date_str = post['date'].strftime("%d.%m %H:%M")
            media_icon = "📷" if post.get('media') else ""
            views_icon = f" 👁️{post.get('views', 0)}" if post.get('views', 0) > 0 else ""
            
            print(f"   ⭐ #{i} [{date_str}] {media_icon}{views_icon}")
            text = (post['text'] or '').replace('\n', ' ')[:80] + "..." if len((post['text'] or '').replace('\n', ' ')) > 80 else (post['text'] or '')
            print(f"      {text}")
        
        # Статистика
        print(f"\n   📊 Статистика за период:")
        print(f"      • Постов: {len(valid_posts)}")
        print(f"      • С медиа: {sum(1 for p in valid_posts if p.get('media'))}")
        print(f"      • Активные (score≥4): {len(active_posts)}")
        print(f"      • Средний возраст постов: {hours_ago:.1f}ч")
        
        # Топ тем
        if topic_counts:
            top_topics = sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:5]
            print(f"      • Топ тем: {', '.join([f'{t}({c})' for t, c in top_topics])}")
        
        return {
            'title': title,
            'username': channel.get('username'),
            'posts_count': len(valid_posts),
            'active_posts': len(active_posts),
            'avg_age_hours': round(hours_ago, 1),
            'top_topics': [t for t, c in sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:5]]
        }
        
    except Exception as e:
        print(f"   ❌ Ошибка анализа: {e}")
        return None

async def main():
    """Основная функция"""
    print("=" * 70)
    print("🔍 УМНЫЙ АНАЛИЗАТОР TELEGRAM КАНАЛОВ (Расширенный)")
    print("Показывает самое интересное за время отсутствия в интернете")
    print("Оценка: свежесть + медиа + упоминания + активность + темы")
    print("=" * 70)
    
    channels = await get_channels()
    
    if not channels:
        print("❌ Нет каналов или ошибка при получении")
        return
    
    print(f"\n📊 Найдено {len(channels)} каналов для анализа...")
    print("⏳ Это может занять несколько минут...\n")
    
    results = []
    for channel in channels:
        result = await analyze_channel(channel)
        if result:
            results.append(result)
    
    if not results:
        print("\n❌ Не удалось проанализировать каналы")
        return
    
    print(f"\n{'='*70}")
    print("✅ Анализ завершен! Проанализировано {} каналов".format(len(results)))
    print("=" * 70)

# Запуск
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
