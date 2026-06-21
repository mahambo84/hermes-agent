#!/usr/bin/env python3
"""Тест для проверки получения сообщений из Telegram канала"""

import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from pyrogram import Client
from pyrogram.types import Message

load_dotenv()

API_ID = os.getenv("TELEGRAM_API_ID")
API_HASH = os.getenv("TELEGRAM_API_HASH")
SESSION_FILE = Path.home() / ".hermes" / "digest" / "runtime" / "tg_sessions" / "digest_user.session"

async def test_channel():
    client = Client(
        name="test_monitor_direct",
        api_id=int(API_ID),
        api_hash=API_HASH,
        session=str(SESSION_FILE),
        workdir=str(SESSION_FILE.parent),
        in_memory=False,
    )
    
    await client.start()
    print(f"✅ Вход как: {client.me.first_name} @{client.me.username}")
    
    # Тестовый канал - vc.ru
    chat_id = "-1001236920376"  # ID из предыдущего вывода
    chat_title = "vc.ru"
    print(f"\n🔍 Проверяем канал: {chat_title} (ID: {chat_id})")
    
    try:
        # Сначала проверяем доступ к чату
        chat_info = await client.get_chat(chat_id)
        print(f"✅ Доступ к читу есть. Тип: {chat_info.type}, Название: {getattr(chat_info, 'title', 'N/A')}")
        
        messages = []
        async for message in client.get_history(chat_id, limit=5):
            if isinstance(message, Message) and not getattr(message, 'empty', False):
                date_str = str(message.date)
                from datetime import datetime
                dt = datetime.fromtimestamp(int(date_str))
                date_str = dt.strftime("%d.%m %H:%M")
                
                messages.append({
                    'text': message.text or "[Нет текста]",
                    'author': getattr(message.from_user, 'first_name', 'Unknown') if message.from_user else "System",
                    'date': date_str,
                })
        
        print(f"✅ Получено {len(messages)} сообщений")
        for msg in messages:
            print(f"   [{msg['date']}] {msg['author']}: {msg['text'][:100]}")
            
    except Exception as e:
        print(f"❌ Ошибка: {e}")
    
    await client.stop()

if __name__ == "__main__":
    asyncio.run(test_channel())
