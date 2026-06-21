#!/usr/bin/env python3
"""
Telegram Channels Quick Test - Быстрый тест одного канала
Использовать для отладки и проверки конкретных каналов
"""

import asyncio
from pathlib import Path
from dotenv import load_dotenv
from pyrogram import Client

load_dotenv()

API_ID = int(Path.home() / ".hermes" / ".env".read_text().split("TELEGRAM_API_ID=")[1].split("\n")[0])
API_HASH = Path.home() / ".hermes" / ".env".read_text().split("TELEGRAM_API_HASH=")[1].split("\n")[0]
SESSION_FILE = Path.home() / ".hermes" / "digest" / "runtime" / "tg_sessions" / "digest_user.session"

client = None

async def get_client():
    global client
    if client is None:
        client = Client(
            name="test_user",
            api_id=int(API_ID),
            api_hash=API_HASH,
            workdir=str(SESSION_FILE.parent),
            in_memory=False,
            no_updates=True,
        )
        await client.start()
        user = await client.get_me()
        print(f"✅ Вход как: @{user.username}")
    return client

async def test_channel(username):
    """Тестирование одного канала"""
    try:
        chat = await client.get_chat(username)
        print(f"\n📌 {chat.title or username} - @{getattr(chat, 'username', 'none')}")
        print(f"   👥 Участников: {getattr(chat, 'members_count', 'unknown')}")
        
        # Получаем последние 10 постов
        posts = []
        async for msg in client.get_chat_history(username, limit=10):
            post_data = {
                'text': getattr(msg, 'text', ''),
                'date': getattr(msg, 'date', None),
                'views': getattr(msg, 'views', 0) or 0,
                'has_media': bool(getattr(msg, 'media', None)),
            }
            posts.append(post_data)
        
        print(f"   📊 Постов: {len(posts)}")
        media_count = sum(1 for p in posts if p['has_media'])
        print(f"   📷 С медиа: {media_count}/{len(posts)}")
        
    except Exception as e:
        print(f"   ❌ Ошибка: {e}")

async def main():
    username = input("Введите юзернейм канала (@): ").strip()
    if not username.startswith("@"):
        username = "@" + username
    
    client = await get_client()
    await test_channel(username)

if __name__ == "__main__":
    asyncio.run(main())
