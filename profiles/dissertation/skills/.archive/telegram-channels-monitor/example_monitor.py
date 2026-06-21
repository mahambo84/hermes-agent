#!/usr/bin/env python3
"""
Telegram Channels Monitor - Показать последние посты из всех подписок
Выводит:
1. Статистику (количество каналов, групп, ботов)
2. Список последних 5 постов из каждого публичного чата
3. Группировку по типам чатов

Использует Pyrogram для работы с Telegram API
"""

import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.types import Message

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
_g_client = None

async def get_client():
    global _g_client
    if _g_client is None:
        print("🔄 Использование Pyrogram...")
        print(f"   Session файл: {SESSION_FILE}")
        print(f"   API ID: {API_ID}")
        
        # Создаём клиента с существующей сессией
        _g_client = Client(
            name="digest_user",
            api_id=int(API_ID),
            api_hash=API_HASH,
            workdir=str(SESSION_FILE.parent),
            in_memory=False,
        )
        
        await _g_client.start()
        print(f"✅ Вход как: {_g_client.me.first_name} @{_g_client.me.username}")
        
        return _g_client
    
    return _g_client

async def get_subscriptions():
    """Получить список подписок (каналов, групп, ботов)"""
    try:
        client = await get_client()
        
        dialogs = client.get_dialogs()
        channels = []
        
        count = 0
        async for dialog in dialogs:
            chat = dialog.chat
            
            # Исключаем личные чаты (кроме ботов) и архивированные
            if chat.type == 'private' and not str(chat.id).startswith('-100') and not isinstance(chat, types.User):
                continue
            
            channels.append(dialog)
            count += 1
        
        print(f"   Получено {count} диалогов...")
        return channels
    except Exception as e:
        print(f"❌ Ошибка получения подписок: {e}")
        import traceback
        traceback.print_exc()
        return []

async def get_last_messages(chat_id, chat_title, limit=5):
    """Получить последние сообщения из чата"""
    try:
        client = await get_client()
        
        # Сначала проверяем доступ к чату
        chat_info = await client.get_chat(chat_id)
        
        messages = []
        
        # Используем get_history для получения истории сообщений
        async for message in client.get_history(chat_id, limit=limit):
            if not isinstance(message, Message):
                continue
            
            # Пропускаем пустые сообщения
            if getattr(message, 'empty', False):
                continue
            
            # Форматируем дату
            date_str = str(message.date)
            try:
                from datetime import datetime
                dt = datetime.fromtimestamp(int(date_str))
                date_str = dt.strftime("%d.%m %H:%M")
            except:
                pass
            
            messages.append({
                'id': message.id,
                'date': date_str,
                'text': message.text or "[Нет текста]",
                'author': getattr(message.from_user, 'first_name', 'Unknown') if message.from_user else "System",
            })
        
        print(f"   ✅ Получено {len(messages)} сообщений из {chat_title}")
        return messages
    except Exception as e:
        # Выводим детальную ошибку для отладки
        error_msg = str(e)
        if "FloodWait" in error_msg or "Rate limit" in error_msg:
            print(f"   ⚠️  Лимит API (FloodWait): {chat_title}")
        elif "ChannelPrivate" in error_msg or "not a member" in error_msg:
            print(f"   ⚠️  Нет доступа к чату: {chat_title}")
        else:
            # print(f"   ⚠️  Ошибка получения сообщений из {chat_title}: {e}")
            pass
        return []

async def main():
    """Основная функция"""
    print("=" * 70)
    print("📱 TELEGRAM CHANNELS MONITOR (Pyrogram)")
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
    
    # Публичные чаты для анализа постов
    public_chats = channel_chats + group_chats + bot_chats
    
    print(f"\n📋 Последние посты из публичных чатов ({len(public_chats)}):")
    print("=" * 80)
    
    # Группируем результаты по типам
    results = {
        'channels': [],
        'groups': [],
        'bots': []
    }
    
    for chat in public_chats:
        username = getattr(chat, 'username', 'Без юзернейма')
        title = getattr(chat, 'title', None)
        
        if title:
            name = f"{title} - @{username}"
        else:
            name = f"@{username}"
        
        print(f"\n📌 {name}")
        print("-" * 80)
        
        messages = await get_last_messages(chat.id, name, limit=5)
        
        if messages:
            for msg in messages:
                date_str = msg['date'].strftime("%d.%m %H:%M") if hasattr(msg['date'], 'strftime') else str(msg['date'])
                print(f"   [{date_str}] {msg['author']}:")
                print(f"      {msg['text'][:200]}{'...' if len(msg['text']) > 200 else ''}")
        else:
            print("   ⚠️  Нет доступных сообщений")
        
        # Сохраняем результаты
        if 'channel' in str(chat.type).lower():
            results['channels'].append((name, messages))
        elif 'group' in str(chat.type).lower() or 'supergroup' in str(chat.type).lower():
            results['groups'].append((name, messages))
        elif 'bot' in str(chat.type).lower():
            results['bots'].append((name, messages))
    
    print("\n" + "=" * 80)
    print(f"✅ Обработано: {len(public_chats)} публичных чатов")
    
    # Итоговая статистика по постам
    total_posts = sum(len(msgs) for _, msgs in results['channels']) + \
                  sum(len(msgs) for _, msgs in results['groups']) + \
                  sum(len(msgs) for _, msgs in results['bots'])
    
    print(f"📝 Всего постов получено: {total_posts}")
    print("=" * 70)

# Запуск
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"❌ Ошибка запуска: {e}")
        import traceback
        traceback.print_exc()
