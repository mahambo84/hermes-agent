#!/usr/bin/env python3
"""
Hermes Agent Manager via Gmail
Управление агентом Hermes через почтовые сообщения
"""
import sys
import os
import re
import json
from datetime import datetime
import imaplib
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import decode_header

# Путь к hermes_constants
sys.path.insert(0, '/home/maksim/.hermes/hermes-agent')

try:
    from hermes_constants import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
except ImportError:
    print("⚠️  hermes_constants не найден")
    TELEGRAM_BOT_TOKEN = None
    TELEGRAM_CHAT_ID = None


class HermesGmailManager:
    """Управление Hermes через Gmail"""
    
    def __init__(self):
        self.config = {}
        self._load_config()
    
    def _load_config(self):
        """Загрузка конфигурации"""
        env_file = '/home/maksim/.hermes/.env'
        
        try:
            with open(env_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('#') or not line:
                        continue
                    
                    if '=' in line:
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip()
                        
                        import os
                        if value.startswith('$('):
                            var_name = value[2:-1]
                            value = os.environ.get(var_name, '')
                        
                        if key == 'EMAIL_ADDRESS':
                            self.config['email'] = value
                        elif key == 'GMAIL_APP_PASSWORD':
                            self.config['app_password'] = value
                        elif key == 'GMAIL_SMTP_HOST':
                            self.config['smtp_host'] = value
                        elif key == 'GMAIL_SMTP_PORT':
                            self.config['smtp_port'] = int(value) if value.isdigit() else 587
                        elif key == 'EMAIL_IMAP_HOST':
                            self.config['imap_host'] = value
                        elif key == 'EMAIL_IMAP_PORT':
                            self.config['imap_port'] = int(value) if value.isdigit() else 993
                        
        except Exception as e:
            print(f"⚠️  Ошибка чтения .env: {e}")
    
    def send_command(self, command, email=None):
        """Отправка команды через email"""
        try:
            msg = MIMEMultipart()
            msg['From'] = self.config['email']
            msg['To'] = email or self.config['email']
            msg['Subject'] = f'🤖 HERMES COMMAND: {command}'
            
            body = f"""📧 Hermes Agent Command

Команда: {command}
Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

Пожалуйста, выполните эту команду и отправьте результат на этот email.

---
Система управления через Gmail активна.
Вы можете отправлять команды в виде текста или JSON.
"""
            
            msg.attach(MIMEText(body, 'plain', 'utf-8'))
            
            context = ssl.create_default_context()
            smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.gmail.com'), 
                               self.config.get('smtp_port', 587), timeout=10)
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(self.config['email'], self.config['app_password'])
            
            smtp.send_message(msg)
            print(f"✅ Команда отправлена: {command}")
            smtp.quit()
            
        except Exception as e:
            print(f"❌ Ошибка отправки: {e}")
            return False
        
        return True
    
    def process_command_email(self, email_id):
        """Обработка входящего письма с командой"""
        try:
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.gmail.com'), 
                                    self.config.get('imap_port', 993))
            mail.login(self.config['email'], self.config['app_password'])
            
            # Выбираем папку INBOX
            mail.select('INBOX')
            
            # Получаем письмо
            status, msg_data = mail.fetch(str(email_id), '(RFC822)')
            if isinstance(msg_data[0][1], bytes):
                envelope_str = msg_data[0][1].decode('utf-8', errors='replace')
            else:
                envelope_str = str(msg_data[0][1])
            
            # Парсим заголовки
            from email import message_from_string
            msg = message_from_string(envelope_str)
            
            subject = msg.get('Subject', '')
            sender = msg.get('From', 'Unknown')
            date = msg.get('Date', '')
            
            print(f"\n{'='*60}")
            print(f"📥 Получена команда от: {sender}")
            print(f"Тема: {subject}")
            print(f"{'='*60}\n")
            
            # Извлекаем тело письма
            status, body = mail.fetch(str(email_id), '(BODY[TEXT])')
            if isinstance(body[0][1], bytes):
                email_body = body[0][1].decode('utf-8', errors='replace')
            else:
                email_body = str(body[0][1])
            
            # Парсим команду
            command = self._parse_command(email_body)
            
            if not command:
                print("⚠️  Не распознана команда")
                return
            
            print(f"🔧 Команда для выполнения: {command}\n")
            
            # Выполняем команду
            result = self._execute_command(command, email_body)
            
            # Формируем ответ
            response = self._format_response(subject, command, result)
            
            # Отправляем ответ
            print(f"\n📤 Отправка ответа...")
            self.send_command(response, sender)
            
            print("✅ Ответ отправлен!")
            
            mail.logout()
            
        except Exception as e:
            print(f"❌ Ошибка обработки: {e}")
    
    def _parse_command(self, email_body):
        """Парсинг команды из текста"""
        # Проверяем JSON
        json_match = re.search(r'```json\s*(.*?)\s*```', email_body, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(1))
                return data.get('command', '')
            except:
                pass
        
        # Ищем команды в тексте
        commands = {
            'test': r'\btest\b|\bпроверить\b|\bтест\b',
            'status': r'\bstatus\b|\bстатус\b|\bсостояние\b',
            'help': r'\bhelp\b|\bпомощь\b|\bкак\b',
            'news': r'\bnews\b|\bновости\b|\bдайджест\b',
            'weather': r'\bweather\b|\bпогода\b',
        }
        
        for cmd, pattern in commands.items():
            if re.search(pattern, email_body, re.IGNORECASE):
                return cmd
        
        # Проверяет на наличие команды в заголовке
        subject_match = re.search(r'COMMAND[:\s]+(.+)', email_body)
        if subject_match:
            return subject_match.group(1).strip()
        
        return None
    
    def _execute_command(self, command, context):
        """Выполнение команды"""
        import subprocess
        
        commands = {
            'test': lambda: self._run_test(),
            'status': lambda: self._get_status(),
            'help': lambda: self._show_help(),
            'news': lambda: self._get_news(),
            'weather': lambda: self._get_weather(),
        }
        
        if command in commands:
            return commands[command]()
        else:
            return f"❌ Неизвестная команда: {command}\n\nДоступные команды:\n- test - проверка подключения\n- status - статус системы\n- help - помощь\n- news - новости\n- weather - погода"
    
    def _run_test(self):
        """Тест подключения"""
        try:
            import smtplib
            import ssl
            
            context = ssl.create_default_context()
            smtp = smtplib.SMTP('smtp.gmail.com', 587, timeout=10)
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            
            password = self.config['app_password']
            smtp.login(self.config['email'], password)
            smtp.quit()
            
            return "✅ Подключение к Gmail работает!"
        except Exception as e:
            return f"❌ Ошибка теста: {e}"
    
    def _get_status(self):
        """Получение статуса системы"""
        status = {
            'email': self.config.get('email', 'N/A'),
            'timestamp': datetime.now().isoformat(),
            'system': 'Hermes Agent via Gmail'
        }
        
        # Проверяем окружение
        try:
            import os
            python_version = sys.version
            status['python'] = python_version
        except:
            pass
        
        return json.dumps(status, indent=2, ensure_ascii=False)
    
    def _show_help(self):
        """Показываем помощь"""
        help_text = """📋 Доступные команды для управления Hermes:

1. test - Проверить подключение к Gmail
2. status - Показать статус системы
3. help - Эта справка
4. news - Получить новости (военно-политический дайджест)
5. weather - Получение погоды

Примеры использования:

# Отправить тестовую команду
Тема: COMMAND: test
Тело письма: Пожалуйста, проверьте подключение.

# Или в формате JSON
```json
{
  "command": "test",
  "message": "Проверка соединения"
}
```

# Для получения новостей
Тема: COMMAND: news
Тело письма: Нужен дайджест новостей.

"""
        return help_text
    
    def _get_news(self):
        """Получение новостей"""
        # Здесь можно интегрировать с вашим навыком news_digest
        return "📰 Новости будут доступны после настройки источника"
    
    def _get_weather(self):
        """Получение погоды"""
        return "🌤️  Погода будет доступна после настройки API"


def main():
    """Основная функция"""
    import argparse
    
    manager = HermesGmailManager()
    
    parser = argparse.ArgumentParser(description='Hermes Agent Manager via Gmail')
    parser.add_argument('--command', choices=['send', 'process'], required=True,
                       help='Команда')
    parser.add_argument('--email', help='Email для отправки команды')
    parser.add_argument('--id', help='ID письма для обработки')
    
    args = parser.parse_args()
    
    if args.command == 'send':
        # Отправка команды
        command = input("Введите команду: ").strip()
        if not command:
            print("❌ Команда не введена")
            return
        
        manager.send_command(command, args.email)
    
    elif args.command == 'process':
        # Обработка входящего письма
        if not args.id:
            print("❌ Требуется --id")
            return
        
        manager.process_command_email(args.id)


if __name__ == '__main__':
    main()
