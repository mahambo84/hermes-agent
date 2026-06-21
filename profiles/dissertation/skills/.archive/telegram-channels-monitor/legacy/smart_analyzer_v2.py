#!/usr/bin/env python3
"""
Telegram Channels Smart Analyzer - Умный анализатор Telegram-каналов v2
Улучшенная версия с оценкой активности вместо просмотров
"""

import asyncio
import os
from pathlib import Path
from datetime import datetime, timedelta
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.errors import FloodWait, ChannelPrivate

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

client = None

async def get_client():
    global client
    if client is None:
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
    return client

async def get_channel_info(username):
    """Получить информацию о канале"""
    try:
        client = await get_client()
        chat = await client.get_chat(username)
        return chat
    except Exception as e:
        print(f"❌ Ошибка получения информации: {e}")
        return None

def calculate_interest_v2(msg, current_time=None):
    """Рассчитать интерес к одному посту (v2 - без просмотров)"""
    score = 0
    
    if current_time is None:
        current_time = datetime.now()
    
    # Время публикации (свежие посты = более актуальны)
    msg_date = getattr(msg, 'date', None)
    if msg_date:
        age_hours = (current_time - msg_date).total_seconds() / 3600
        
        if age_hours < 1:
            score += 3  # Очень свежий
        elif age_hours < 4:
            score += 2  # Свежий
        elif age_hours < 24:
            score += 1  # За сутки
    
    # Медиа контент
    if getattr(msg, 'media', None):
        score += 3  # Медиа всегда интересно
    
    # Короткие сообщения (быстрые реакции)
    text = msg.text if hasattr(msg, 'text') else str(msg.text)
    if text:
        if len(text) < 50:
            score += 2  # Очень короткое - реакция
        elif len(text) < 150:
            score += 1  # Короткое сообщение
    
    # Упоминания (активность участников)
    mentions = getattr(msg, 'mentions', [])
    if mentions:
        score += len(mentions) * 2  # Каждое упоминание +2 балла
    
    return score

async def get_posts_with_stats(username, limit=20):
    """Получить посты со статистикой"""
    try:
        client = await get_client()
        posts = []
        
        async for msg in client.get_chat_history(username, limit=limit):
            views = getattr(msg, 'views', 0) or 0
            
            posts.append({
                'msg': msg,
                'text': str(msg.text) if msg.text else None,
                'has_media': bool(getattr(msg, 'media', None)),
                'views': views,
                'date': msg.date,
                'id': msg.id
            })
        
        return posts
    except Exception as e:
        print(f"❌ Ошибка получения постов: {e}")
        return []

async def main():
    print("="*80)
    print("🔍 УМНЫЙ АНАЛИЗАТОР TELEGRAM КАНАЛОВ v2")
    print("Показывает самое интересное за время отсутствия в интернете")
    print("Оценка: свежесть + медиа + упоминания + активность")
    print("="*80)
    
    # Каналы для анализа
    channels = [
        ("skodakodiaq_chat", "Шкода Кодиак"),
        ("Moscow_Central_Diameters_3", "МЦД-3 Раменское-Зеленоград"),
        ("cyber_MipZ", "КиберВойна и мiрZ"),
    ]
    
    current_time = datetime.now()
    
    for username, title in channels:
        print(f"\n{'='*60}")
        print(f"📌 {title} - @{username}")
        
        chat = await get_channel_info(username)
        if not chat:
            continue
        
        members = getattr(chat, 'members_count', 'неизвестно')
        print(f"   👥 Участников: {members}")
        
        posts = await get_posts_with_stats(username, limit=30)
        if not posts:
            print("   ⚠️ Нет доступных сообщений")
            continue
        
        # Сортируем по интересности (v2 - без async)
        sorted_posts = sorted(posts, key=lambda p: calculate_interest_v2(p['msg'], current_time), reverse=True)
        
        # Показываем топ-5 самых интересных постов
        print(f"\n   🔥 Топ-5 самых интересных постов:")
        print("   " + "-"*60)
        
        for i, post in enumerate(sorted_posts[:5], 1):
            text = post['text'][:70] if post['text'] else "[Медиа]"
            date_str = post['date'].strftime("%d.%m %H:%M") if post['date'] else "неизвестно"
            
            # Оценка интереса
            interest = calculate_interest_v2(post['msg'], current_time)
            emoji = "🔥" if interest >= 6 else "⭐" if interest >= 4 else "•"
            
            print(f"\n   {emoji} #{i} [{date_str}]")
            print(f"      {text}")
            
            # Детали оценки
            age_hours = (current_time - post['date']).total_seconds() / 3600 if post['date'] else 0
            print(f"      Возраст: {age_hours:.1f}ч, Медиа: {'Да' if post['has_media'] else 'Нет'}, Просмотров: {post['views']}")
        
        # Итоговая статистика за период
        total_posts = len(posts)
        media_count = sum(1 for p in posts if p['has_media'])
        recent_count = sum(1 for p in posts if calculate_interest_v2(p['msg'], current_time) >= 4)
        
        print(f"\n   📊 Статистика за период:")
        print(f"      Постов: {total_posts}")
        print(f"      С медиа: {media_count}")
        print(f"      Активные (score≥4): {recent_count}")
    
    print("\n" + "="*80)
    print("✅ Анализ завершен!")
    print("="*80)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
