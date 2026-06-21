#!/usr/bin/env python3
"""
Telegram Channels Monitor - Базовый монитор подписок через Pyrogram
Мониторинг Telegram-каналов пользователя @mohambo (Максим)

Использует навык: telegram-channels-manager
"""

import asyncio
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

# Глобальный клиент - создаём один раз
client = None

async def get_client():
    global client
    if client is None:
        print("🔄 Использование Pyrogram...")
        print(f"   Session файл: {SESSION_FILE}")
        print(f"   API ID: {API_ID}")
        
        # Создаём клиента с существующей сессией - используем то же имя что и в check_subscriptions.py
        client = Client(
            name="digest_user",  # Важно: имя должно совпадать с именем сессии
            api_id=int(API_ID),
            api_hash=API_HASH,
            workdir=str(SESSION_FILE.parent),
            in_memory=False,
            no_updates=True,
        )
        
        await client.start()
        user = await client.get_me()
        print(f"\n✅ Вход как: @{user.username} ({user.first_name})")
    
    return client

class TelegramChannelsMonitor:
    def __init__(self):
        self.session_file = SESSION_FILE
    
    async def get_subscriptions(self, limit=50):
        """Получить список подписок"""
        try:
            client = await get_client()
            
            print("🔄 Получение списка диалогов...")
            chats = []
            count = 0
            async for dialog in client.get_dialogs(limit=limit):
                chats.append(dialog)
                count += 1
                if count % 20 == 0:
                    print(f"   Получено {count} диалогов...")
            
            return chats
        except Exception as e:
            print(f"❌ Ошибка получения подписок: {e}")
            return []
    
    async def get_channel_posts(self, chat_id, limit=10):
        """Получить последние посты из канала"""
        try:
            client = await get_client()
            
            # Используем get_chat_history с параметром limit
            messages = []
            async for msg in client.get_chat_history(chat_id, limit=limit):
                messages.append(msg)
                if len(messages) >= limit:
                    break
            
            return messages
        except FloodWait as e:
            print(f"⏳ Жду {e.value} секунд...")
            await asyncio.sleep(e.value)
            return await self.get_channel_posts(chat_id, limit)
        except Exception as e:
            print(f"❌ Ошибка: {e}")
            return []
    
    async def run(self):
        """Основной цикл мониторинга"""
        print("=" * 70)
        print("📱 TELEGRAM CHANNELS MONITOR (Pyrogram)")
        print(f"👤 Аккаунт: @mohambo (Максим)")
        print("=" * 70)
        
        channels = await self.get_subscriptions(limit=30)
        
        if not channels:
            print("❌ Нет подписок или ошибка при получении")
            return
        
        for i, dialog in enumerate(channels, 1):
            chat = dialog.chat
            username = getattr(chat, 'username', 'Без юзернейма')
            
            try:
                messages = await self.get_channel_posts(chat.id, limit=5)
                print(f"\n📢 {i}. {getattr(chat, 'title', 'Без названия')} - @{username}")
                
                for msg in messages:
                    text = str(msg.text)[:100] if msg.text else "[Медиа]"
                    date_str = msg.date.strftime("%d.%m %H:%M") if msg.date else "неизвестно"
                    print(f"   • [{date_str}] {text}...")
                    
            except Exception as e:
                print(f"   ❌ Ошибка: {e}")
            
            await asyncio.sleep(1)  # Уважайте лимиты API
        
        print("\n" + "=" * 70)
        print(f"✅ Завершено: просмотрено {len(channels)} каналов")
        print("=" * 70)

# Запуск
if __name__ == "__main__":
    try:
        monitor = TelegramChannelsMonitor()
        asyncio.run(monitor.run())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
