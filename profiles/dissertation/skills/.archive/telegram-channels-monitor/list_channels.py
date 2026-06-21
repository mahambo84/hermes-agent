#!/usr/bin/env python3
"""
Telegram Channels List - Получить список только каналов (без групп и ботов)
Выводит JSON для использования в анализаторе
"""

import asyncio
import json
import os
from pathlib import Path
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

async def get_client():
    """Получить или создать клиента"""
    client = Client(
        name="channels_list",
        api_id=int(API_ID),
        api_hash=API_HASH,
        workdir=str(SESSION_FILE.parent),
        in_memory=False,
        no_updates=True,
    )
    
    await client.start()
    user = await client.get_me()
    return client, user

async def get_channels():
    """Получить список только каналов"""
    try:
        client, user = await get_client()
        
        print("🔄 Получение списка каналов...")
        channels = []
        count = 0
        
        async for dialog in client.get_dialogs(limit=200):
            chat = dialog.chat
            chat_type = str(chat.type).lower()
            
            # Берём только каналы и супергруппы
            if 'channel' in chat_type or (chat_type == 'supergroup' and hasattr(chat, 'title')):
                channels.append({
                    'id': chat.id,
                    'title': chat.title,
                    'username': getattr(chat, 'username', None),
                    'type': chat_type,
                    'unread_count': dialog.unread_count
                })
                count += 1
                if count % 30 == 0:
                    print(f"   Получено {count} каналов...")
        
        return channels
    except Exception as e:
        print(f"❌ Ошибка получения каналов: {e}")
        return []

async def main():
    """Основная функция"""
    print("=" * 70)
    print("📱 TELEGRAM CHANNELS LIST (JSON)")
    print("=" * 70)
    
    channels = await get_channels()
    
    if not channels:
        print("❌ Нет каналов или ошибка при получении")
        return
    
    # Выводим статистику
    print(f"\n📊 Статистика:")
    print(f"   • Всего каналов: {len(channels)}")
    
    # Выводим список каналов в JSON
    print("\n📋 Список каналов (JSON):")
    print(json.dumps(channels, ensure_ascii=False, indent=2))
    
    print("=" * 70)

# Запуск
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
