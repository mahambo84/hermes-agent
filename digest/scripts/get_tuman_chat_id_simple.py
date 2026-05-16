#!/usr/bin/env python3
"""Скрипт для получения Chat ID канала @TumanChannel (упрощённая версия)"""

import sys
import os

# Добавляем путь к скриптам
sys.path.insert(0, '/home/maksim/.hermes/digest/scripts')

from telegram_mtproto_client import TelegramMTProtoClient

def main():
    print("=" * 60)
    print("ПОЛУЧЕНИЕ CHAT ID ДЛЯ @TumanChannel")
    print("=" * 60)
    
    # Создаём клиента без явной инициализации сессии
    client = TelegramMTProtoClient()
    
    # Получаем мета-информацию о канале
    channel_username = "TumanChannel"
    
    print("\nПолучение информации о канале: @" + channel_username)
    
    try:
        # Используем get_chat_meta напрямую
        chat_info = client.get_chat_meta(channel_username)
        
        if chat_info:
            print("Успешно!")
            print("   Chat ID:", chat_info.get('id'))
            print("   Title:", chat_info.get('title'))
            print("   Type:", chat_info.get('type'))
            
            # Сохраняем в файл для использования
            import json
            with open('/tmp/tuman_chat_id.json', 'w') as f:
                json.dump({
                    'chat_id': chat_info['id'], 
                    'username': channel_username,
                    'title': chat_info.get('title'),
                    'type': chat_info.get('type')
                }, f, indent=2)
            
            print("\n   Chat ID сохранён в /tmp/tuman_chat_id.json")
            return 0
        else:
            print("get_chat_meta вернул None")
            return 1
            
    except Exception as e:
        print("Ошибка:", str(e))
        import traceback
        traceback.print_exc()
        return 1

if __name__ == '__main__':
    sys.exit(main())
