#!/usr/bin/env python3
"""
Telegram Bot для управления Hermes Agent
Позволяет отправлять команды и получать ответы через Telegram
"""
import sys
import os
import re
import json
from datetime import datetime
import requests

# Путь к hermes_constants
sys.path.insert(0, '/home/maksim/.hermes/hermes-agent')

try:
    from hermes_constants import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
except ImportError:
    print("⚠️  hermes_constants не найден")
    # Попытка получить из .env
    with open('/home/maksim/.hermes/.env', 'r') as f:
        for line in f:
            if line.startswith('TELEGRAM_BOT_TOKEN='):
                TELEGRAM_BOT_TOKEN = line.split('=', 1)[1].strip()
            elif line.startswith('TELEGRAM_CHAT_ID='):
                TELEGRAM_CHAT_ID = line.split('=', 1)[1].strip()

if not TELEGRAM_BOT_TOKEN:
    print("❌ TELEGRAM_BOT_TOKEN не найден. Создайте бота у @BotFather")
    sys.exit(1)


class TelegramHermesManager:
    """Управление Hermes через Telegram"""
    
    def __init__(self):
        self.url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
    
    def send_message(self, chat_id, text, parse_mode='Markdown'):
        """Отправка сообщения в Telegram"""
        try:
            payload = {
                'chat_id': chat_id,
                'text': text,
                'parse_mode': parse_mode
            }
            
            response = requests.post(f'{self.url}/sendMessage', json=payload, timeout=10)
            response.raise_for_status()
            
            return True
        except Exception as e:
            print(f"❌ Ошибка отправки: {e}")
            return False
    
    def send_command(self, command, chat_id=None):
        """Отправка команды через Telegram"""
        if not chat_id:
            chat_id = TELEGRAM_CHAT_ID
        
        text = f"/command {command}"
        
        print(f"📤 Отправка команды: {text}")
        return self.send_message(chat_id, text)
    
    def process_command(self, message):
        """Обработка входящего сообщения"""
        # Проверяем на команду
        if message.startswith('/'):
            parts = message.split(maxsplit=1)
            command = parts[0]
            args = parts[1] if len(parts) > 1 else ''
            
            print(f"\n{'='*60}")
            print(f"📥 Получена команда: {command}")
            print(f"Аргументы: {args}")
            print(f"{'='*60}\n")
            
            # Выполняем команду
            result = self._execute_command(command, args)
            
            # Отправляем ответ
            print(f"\n📤 Отправка ответа...")
            self.send_message(TELEGRAM_CHAT_ID, result)
            
            return True
        else:
            print("⚠️  Не распознана команда")
            return False
    
    def _execute_command(self, command, args):
        """Выполнение команды"""
        commands = {
            '/test': lambda args: self._run_test(),
            '/status': lambda args: self._get_status(),
            '/help': lambda args: self._show_help(),
            '/news': lambda args: self._get_news(),
            '/weather': lambda args: self._get_weather(),
        }
        
        if command in commands:
            return commands[command](args)
        else:
            return f"❌ Неизвестная команда: {command}\n\nДоступные команды:\n- /test - проверка подключения\n- /status - статус системы\n- /help - помощь\n- /news - новости\n- /weather - погода"
    
    def _run_test(self, args):
        """Тест подключения"""
        try:
            import smtplib
            import ssl
            
            context = ssl.create_default_context()
            smtp = smtplib.SMTP('smtp.gmail.com', 587, timeout=10)
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            
            password = 'gdmetzprshnsspyj'
            smtp.login('hramof@gmail.com', password)
            smtp.quit()
            
            return "✅ Подключение к Gmail работает!"
        except Exception as e:
            return f"❌ Ошибка теста: {e}"
    
    def _get_status(self, args):
        """Получение статуса системы"""
        status = {
            'email': 'hramof@gmail.com',
            'timestamp': datetime.now().isoformat(),
            'system': 'Hermes Agent via Telegram'
        }
        
        try:
            import os
            python_version = sys.version
            status['python'] = python_version
        except:
            pass
        
        return json.dumps(status, indent=2, ensure_ascii=False)
    
    def _show_help(self, args):
        """Показываем помощь"""
        help_text = """📋 Доступные команды для управления Hermes:

1. /test - Проверить подключение к Gmail
2. /status - Показать статус системы
3. /help - Эта справка
4. /news - Получить новости (военно-политический дайджест)
5. /weather - Получение погоды

Примеры использования:

# Отправить тестовую команду
/test

# Для получения статуса
/status

# Для получения новостей
/news

"""
        return help_text
    
    def _get_news(self, args):
        """Получение новостей"""
        return "📰 Новости будут доступны после настройки источника"
    
    def _get_weather(self, args):
        """Получение погоды"""
        return "🌤️  Погода будет доступна после настройки API"


def main():
    """Основная функция"""
    manager = TelegramHermesManager()
    
    # Получаем последнее сообщение от пользователя
    try:
        response = requests.get(f'{manager.url}/getUpdates', timeout=10)
        data = response.json()
        
        if data.get('result'):
            update = data['result'][0]
            message = update.get('message', {}).get('text', '')
            
            print(f"📥 Новое сообщение от {update.get('from', {}).get('username', 'Unknown')}")
            
            # Обрабатываем команду
            manager.process_command(message)
        else:
            print("⚠️  Нет новых сообщений")
    
    except Exception as e:
        print(f"❌ Ошибка получения обновлений: {e}")


if __name__ == '__main__':
    main()
