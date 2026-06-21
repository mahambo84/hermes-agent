#!/usr/bin/env python3
"""
Telegram Channels Monitor - Получить список активных подписок
Выводит список всех подписанных каналов в формате для Telegram

Использует навык: telegram-channels-monitor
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

async def get_subscriptions():
    """Получить список подписок"""
    try:
        client = await get_client()
        
        print("🔄 Получение списка диалогов...")
        chats = []
        count = 0
        async for dialog in client.get_dialogs(limit=100):
            chats.append(dialog)
            count += 1
            if count % 20 == 0:
                print(f"   Получено {count} диалогов...")
        
        return chats
    except Exception as e:
        print(f"❌ Ошибка получения подписок: {e}")
        return []

async def main():
    """Основная функция"""
    print("=" * 70)
    print("📱 TELEGRAM CHANNELS LIST (Pyrogram)")
    print(f"👤 Аккаунт: @mohambo (Максим)")
    print("=" * 70)
    
    channels = await get_subscriptions()
    
    if not channels:
        print("❌ Нет подписок или ошибка при получении")
        return
    
    # Группируем по типам чатов
    private_chats = []
    group_chats = []
    channel_chats = []
    bot_chats = []
    
    for dialog in channels:
        chat = dialog.chat
        chat_type = str(chat.type).lower()
        
        if 'private' in chat_type:
            private_chats.append(chat)
        elif 'group' in chat_type:
            group_chats.append(chat)
        elif 'channel' in chat_type or 'supergroup' in chat_type:
            channel_chats.append(chat)
        elif 'bot' in chat_type:
            bot_chats.append(chat)
    
    # Выводим статистику
    print(f"\n📊 Статистика:")
    print(f"   • Каналы: {len(channel_chats)}")
    print(f"   • Группы: {len(group_chats)}")
    print(f"   • Боты: {len(bot_chats)}")
    print(f"   • Личные чаты: {len(private_chats)}")
    
    # Выводим список каналов и групп (исключаем личные чаты)
    public_chats = channel_chats + group_chats + bot_chats
    
    print(f"\n📋 Список подписок ({len(public_chats)} публичных):")
    print("=" * 80)
    
    for i, dialog in enumerate(channels, 1):
        chat = dialog.chat
        
        # Исключаем личные чаты из списка
        if str(chat.type).lower() == 'private' and not getattr(chat, 'title', '').startswith('🤖'):
            continue
        
        username = getattr(chat, 'username', 'Без юзернейма')
        title = getattr(chat, 'title', None)
        
        if title:
            name = f"{title} - @{username}"
        else:
            name = f"@{username}"
        
        print(f"{i}. {name}")
    
    print("=" * 80)
    print(f"✅ Всего подписок: {len(channels)}")
    print(f"📢 Публичные каналы/группы/боты: {len(public_chats)}")
    print("=" * 70)

# Запуск
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
