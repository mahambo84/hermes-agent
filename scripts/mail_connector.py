#!/usr/bin/env python3
"""
Unified Mail Connector for Hermes Agent
Поддержка Yandex и Gmail через IMAP/SMTP
"""
import sys
import os
import socket
import getpass
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
import imaplib
import smtplib

# Путь к hermes_constants
sys.path.insert(0, '/home/maksim/.hermes/hermes-agent')

try:
    from hermes_constants import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
except ImportError:
    print("⚠️  hermes_constants не найден")
    TELEGRAM_BOT_TOKEN = None
    TELEGRAM_CHAT_ID = None


class MailConnector:
    """Класс для подключения к почтовым серверам"""
    
    def __init__(self, provider='yandex'):
        self.provider = provider.lower()
        self.config = {}
        
        if provider == 'yandex':
            self._load_yandex_config()
        elif provider == 'gmail':
            self._load_gmail_config()
        else:
            raise ValueError(f"Неизвестный провайдер: {provider}")
    
    def _load_yandex_config(self):
        """Загрузка конфигурации Yandex"""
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
                        
                        # Разбираем переменные окружения
                        import os
                        if value.startswith('$('):
                            var_name = value[2:-1]
                            value = os.environ.get(var_name, '')
                        
                        if key == 'YANDEX_EMAIL':
                            self.config['email'] = value
                        elif key == 'YANDEX_APP_PASSWORD':
                            self.config['app_password'] = value
                        elif key == 'YANDEX_IMAP_HOST':
                            self.config['imap_host'] = value
                        elif key == 'YANDEX_IMAP_PORT':
                            self.config['imap_port'] = int(value) if value.isdigit() else 993
                        elif key == 'YANDEX_SMTP_HOST':
                            self.config['smtp_host'] = value
                        elif key == 'YANDEX_SMTP_PORT':
                            self.config['smtp_port'] = int(value) if value.isdigit() else 587
                        
        except Exception as e:
            print(f"⚠️  Ошибка чтения .env: {e}")
    
    def _load_gmail_config(self):
        """Загрузка конфигурации Gmail"""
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
                        
        except Exception as e:
            print(f"⚠️  Ошибка чтения .env: {e}")
    
    def test_connection(self):
        """Проверка подключения к серверу"""
        try:
            if self.provider == 'yandex':
                return self._test_yandex()
            elif self.provider == 'gmail':
                return self._test_gmail()
        except Exception as e:
            print(f"❌ Ошибка подключения: {e}")
            return False
        
        return True
    
    def _test_yandex(self):
        """Тест подключения к Yandex"""
        try:
            # Проверка DNS
            socket.gethostbyname(self.config.get('imap_host', 'imap.mail.yandex.ru'))
            print("✅ DNS работает для Yandex")
            
            # Подключение к IMAP
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.mail.yandex.ru'), 
                                     self.config.get('imap_port', 993))
            mail.login(self.config['email'], self.config['app_password'])
            print(f"✅ Успешно подключено к Yandex Mail: {self.config['email']}")
            mail.logout()
            
            return True
            
        except socket.gaierror as e:
            print(f"❌ DNS не работает: {e}")
            return False
        except imaplib.IMAP4.error as e:
            print(f"❌ Ошибка IMAP: {e}")
            return False
        except Exception as e:
            print(f"❌ Ошибка подключения: {e}")
            return False
    
    def _test_gmail(self):
        """Тест подключения к Gmail"""
        try:
            # Проверка DNS
            socket.gethostbyname('smtp.gmail.com')
            print("✅ DNS работает для Gmail")
            
            # Подключение к SMTP
            smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.gmail.com'), 
                               self.config.get('smtp_port', 587))
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            smtp.login(self.config['email'], self.config['app_password'])
            print(f"✅ Успешно подключено к Gmail: {self.config['email']}")
            smtp.quit()
            
            return True
            
        except Exception as e:
            print(f"❌ Ошибка подключения: {e}")
            return False
    
    def send_email(self, to_addr, subject, body):
        """Отправка email"""
        try:
            msg = MIMEMultipart()
            msg['From'] = self.config['email']
            msg['To'] = to_addr
            msg['Subject'] = Header(subject, 'utf-8')
            
            msg.attach(MIMEText(body, 'plain', 'utf-8'))
            
            if self.provider == 'yandex':
                smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.mail.yandex.ru'), 
                                   self.config.get('smtp_port', 587))
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                smtp.login(self.config['email'], self.config['app_password'])
            elif self.provider == 'gmail':
                smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.gmail.com'), 
                                   self.config.get('smtp_port', 587))
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                smtp.login(self.config['email'], self.config['app_password'])
            
            smtp.send_message(msg)
            print(f"✅ Письмо отправлено: {to_addr}")
            smtp.quit()
            
        except Exception as e:
            print(f"❌ Ошибка отправки: {e}")
            return False
        
        return True


def main():
    """Основная функция"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Mail Connector')
    parser.add_argument('--provider', choices=['yandex', 'gmail'], default='yandex',
                       help='Почтовый провайдер')
    parser.add_argument('--command', choices=['test', 'list', 'send'], required=True,
                       help='Команда')
    parser.add_argument('--folder', help='Папка для list')
    parser.add_argument('--to', help='Получатель')
    parser.add_argument('--subject', help='Тема письма')
    parser.add_argument('--body', help='Тело письма')
    
    args = parser.parse_args()
    
    try:
        connector = MailConnector(args.provider)
        
        if args.command == 'test':
            print(f"\n{'='*50}")
            print(f"Тест подключения к {args.provider.upper()}")
            print(f"{'='*50}\n")
            success = connector.test_connection()
            print(f"\nРезультат: {'✅ УСПЕШНО' if success else '❌ ОШИБКА'}\n")
        
        elif args.command == 'list':
            print(f"\n{'='*50}")
            print(f"Почта: {connector.config['email']}")
            print(f"{'='*50}\n")
            
            if connector.provider == 'yandex':
                mail = imaplib.IMAP4_SSL(connector.config.get('imap_host', 'imap.mail.yandex.ru'),
                                        connector.config.get('imap_port', 993))
                mail.login(connector.config['email'], connector.config['app_password'])
                
                if args.folder:
                    mail.select(args.folder)
                else:
                    mail.select('INBOX')
                
                status, messages = mail.search(None, 'ALL')
                emails = messages[0].split()
                
                print(f"Найдено писем: {len(emails)}\n")
                
                for i in reversed(range(max(0, len(emails)-10), len(emails))):
                    status, msg_data = mail.fetch(str(i), '(RFC822)')
                    envelope = msg_data[0][1]
                    
                    # Парсим заголовок
                    from email.header import decode_header
                    subject_bytes = envelope.get((1, 'Subject'), b'')[0][0]
                    subject = decode_header(subject_bytes)[0][0].decode('utf-8', errors='replace')
                    
                    print(f"{i+1}. {subject[:60]}")
                
                mail.logout()
            
        elif args.command == 'send':
            if not args.to or not args.subject or not args.body:
                print("❌ Требуется --to, --subject и --body")
                return
            
            success = connector.send_email(args.to, args.subject, args.body)
            print(f"\nРезультат: {'✅ УСПЕШНО' if success else '❌ ОШИБКА'}\n")
    
    except Exception as e:
        print(f"❌ Критическая ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()
