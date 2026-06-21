#!/usr/bin/env python3
"""
Telegram Channels Smart Analyzer - Умный анализатор Telegram-каналов
Показывает самое интересное за время отсутствия в интернете

Использует навык: telegram-channels-monitor
"""

import asyncio
import os
from pathlib import Path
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

async def get_subscriptions(client):
    """Получить список всех подписок (клиент передан как параметр)"""
    try:
        print("🔄 Получение списка диалогов...")
        dialogs = []
        count = 0
        async for dialog in client.get_dialogs(limit=100):
            dialogs.append(dialog)
            count += 1
            if count % 20 == 0:
                print(f"   Получено {count} диалогов...")
        
        return dialogs
    except Exception as e:
        print(f"❌ Ошибка получения подписок: {e}")
        return []

async def get_channel_info(username):
    """Получить информацию о канале (использует глобальный клиент)"""
    try:
        client = await get_client()
        chat = await client.get_chat(username)
        return chat
    except Exception as e:
        print(f"❌ Ошибка получения информации: {e}")
        return None

def calculate_interest_sync(msg):
    """Рассчитать интерес к одному посту (синхронная версия)"""
    score = 0
    
    # Просмотры
    views = getattr(msg, 'views', 0) or 0
    if views > 100:
        score += 3
    elif views > 50:
        score += 2
    elif views > 10:
        score += 1
    
    # Медиа контент
    if getattr(msg, 'media', None):
        score += 2
    
    # Короткие сообщения (быстрые реакции)
    text = msg.text if hasattr(msg, 'text') else str(msg.text)
    if text and len(text) < 100:
        score += 1
    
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
    """Основная функция - анализ ВСЕХ каналов (использует глобальный клиент)"""
    print("="*80)
    print("🔍 УМНЫЙ АНАЛИЗАТОР TELEGRAM КАНАЛОВ")
    print("Показывает самое интересное за время отсутствия в интернете")
    print("="*80)
    
    # Получаем список всех подписок
    from list_subscriptions import get_subscriptions
    dialogs = await get_subscriptions()
    
    if not dialogs:
        print("❌ Нет подписок или ошибка при получении")
        return
    
    # Фильтруем только каналы и супергруппы (не личные чаты)
    channel_chats = []
    for dialog in dialogs:
        chat_obj = dialog.chat  # Правильно! dialog.chat, не chat.chat
        if chat_obj and ('channel' in str(chat_obj.type).lower() or 'supergroup' in str(chat_obj.type).lower()):
            channel_chats.append(dialog)
    
    print(f"\n📊 Статистика:")
    print(f"   • Каналов для анализа: {len(channel_chats)}")
    
    for dialog in channel_chats:
        chat_obj = dialog.chat  # Правильно!
        username = getattr(chat_obj, 'username', 'без_юзернейма')
        title = getattr(chat_obj, 'title', None) or username
        
        print(f"\n{'='*60}")
        print(f"📌 {title} - @{username}")
        
        try:
            # Получаем информацию о канале
            chat_info = await get_channel_info(username)
            if not chat_info:
                continue
            
            members = getattr(chat_info, 'members_count', 'неизвестно')
            print(f"   👥 Участников: {members}")
            
            # Получаем посты (лимит 100 как просил пользователь)
            posts = await get_posts_with_stats(username, limit=100)
            if not posts:
                print("   ⚠️ Нет доступных сообщений")
                continue
            
            # Сортируем по интересности
            sorted_posts = sorted(posts, key=lambda p: calculate_interest_sync(p['msg']), reverse=True)
            
            # Показываем топ-5 самых интересных постов
            print(f"\n   🔥 Топ-5 самых интересных постов:")
            print("   " + "-"*60)
            
            for i, post in enumerate(sorted_posts[:5], 1):
                text = (post['text'][:70] if post['text'] else "[Медиа]")
                date_str = post['date'].strftime("%d.%m %H:%M") if post['date'] else "неизвестно"
                
                # Оценка интереса
                interest = calculate_interest_sync(post['msg'])
                emoji = "🔥" if interest >= 6 else "⭐" if interest >= 4 else "•"
                
                print(f"\n   {emoji} #{i} [{date_str}]")
                print(f"      {text}")
                print(f"      Просмотров: {post['views']}, Медиа: {'Да' if post['has_media'] else 'Нет'}")
            
            # Итоговая статистика за период
            total_posts = len(posts)
            media_count = sum(1 for p in posts if p['has_media'])
            avg_views = sum(p['views'] for p in posts) / total_posts if total_posts > 0 else 0
            
            print(f"\n   📊 Статистика за период:")
            print(f"      Постов: {total_posts}")
            print(f"      С медиа: {media_count}")
            print(f"      Средние просмотры: {avg_views:.1f}")
            
        except Exception as e:
            print(f"   ❌ Ошибка обработки канала: {e}")
    
    print("\n" + "="*80)
    print("✅ Анализ завершен!")
    print("="*80)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
