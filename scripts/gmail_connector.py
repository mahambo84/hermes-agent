#!/usr/bin/env python3
"""
Gmail Mail Connector for Hermes Agent
Полноценное управление почтовым ящиком через IMAP/SMTP
"""
import sys
import os
import getpass
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
import imaplib
import smtplib
import ssl

# Путь к hermes_constants
sys.path.insert(0, '/home/maksim/.hermes/hermes-agent')

try:
    from hermes_constants import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
except ImportError:
    print("⚠️  hermes_constants не найден")
    TELEGRAM_BOT_TOKEN = None
    TELEGRAM_CHAT_ID = None


class GmailConnector:
    """Класс для подключения к Gmail"""
    
    def __init__(self):
        self.config = {}
        self._load_config()
    
    def _load_config(self):
        """Загрузка конфигурации из .env"""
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
    
    def test_connection(self):
        """Проверка подключения"""
        try:
            # Проверка SMTP
            context = ssl.create_default_context()
            smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.gmail.com'), 
                               self.config.get('smtp_port', 587), timeout=10)
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            
            password = self.config['app_password']
            smtp.login(self.config['email'], password)
            print(f"✅ SMTP подключён: {self.config['email']}")
            smtp.quit()
            
            # Проверка IMAP
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.gmail.com'), 
                                    self.config.get('imap_port', 993))
            mail.login(self.config['email'], password)
            print(f"✅ IMAP подключён: {self.config['email']}")
            mail.logout()
            
            return True
            
        except Exception as e:
            print(f"❌ Ошибка подключения: {e}")
            return False
    
    def list_folders(self):
        """Список папок"""
        try:
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.gmail.com'), 
                                    self.config.get('imap_port', 993))
            mail.login(self.config['email'], self.config['app_password'])
            
            # Получаем список папок
            status, data = mail.list()
            
            print(f"\n{'='*60}")
            print(f"Папки для {self.config['email']}")
            print(f"{'='*60}\n")
            
            folders = []
            for folder in data:
                folder_data = folder.decode().split()
                folder_name = folder_data[-1].strip('"')
                folders.append(folder_name)
                
                # Показываем первые 20 папок
                if len(folders) <= 20:
                    print(f"  {folder_name}")
            
            print(f"\nВсего папок: {len(folders)}")
            
            mail.logout()
            return folders
            
        except Exception as e:
            print(f"❌ Ошибка списка папок: {e}")
            return []
    
    def list_emails(self, folder='INBOX'):
        """Список писем в папке"""
        try:
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.gmail.com'), 
                                    self.config.get('imap_port', 993))
            mail.login(self.config['email'], self.config['app_password'])
            
            # Выбираем папку
            mail.select(folder)
            
            # Получаем список писем
            status, messages = mail.search(None, 'ALL')
            emails = messages[0].split()
            
            print(f"\n{'='*60}")
            print(f"Письма в {folder}: {len(emails)}")
            print(f"{'='*60}\n")
            
            # Показываем последние 20 писем
            for i in reversed(range(max(0, len(emails)-20), len(emails))):
                try:
                    status_raw, msg_data = mail.fetch(str(i), '(RFC822)')
                    
                    # Декодируем envelope из bytes в строку
                    if isinstance(msg_data[0][1], bytes):
                        envelope_str = msg_data[0][1].decode('utf-8', errors='replace')
                    else:
                        envelope_str = str(msg_data[0][1])
                    
                    # Парсим заголовки через email.message
                    from email import message_from_string
                    msg = message_from_string(envelope_str)
                    
                    subject = msg.get('Subject', 'No Subject')
                    sender = msg.get('From', 'Unknown')
                    date = msg.get('Date', '')
                    
                    print(f"{i+1}. {subject[:60]}")
                    print(f"   От: {sender[:50]} | Дата: {date[:20]}")
                except Exception as e:
                    print(f"{i+1}. [Ошибка чтения]")
            
            mail.logout()
            
        except Exception as e:
            print(f"❌ Ошибка списка писем: {e}")
    
    def read_email(self, email_id):
        """Читать письмо"""
        try:
            mail = imaplib.IMAP4_SSL(self.config.get('imap_host', 'imap.gmail.com'), 
                                    self.config.get('imap_port', 993))
            mail.login(self.config['email'], self.config['app_password'])
            
            # Выбираем папку INBOX
            mail.select('INBOX')
            
            # Получаем письмо
            status, msg_data = mail.fetch(str(email_id), '(RFC822)')
            envelope = msg_data[0][1]
            
            # Парсим заголовок
            from email.header import decode_header
            
            subject_bytes = envelope.get((1, 'Subject'), b'')[0][0]
            subject = decode_header(subject_bytes)[0][0].decode('utf-8', errors='replace')
            
            sender_bytes = envelope.get((1, 'From'), b'')[0][0]
            sender = decode_header(sender_bytes)[0][0].decode('utf-8', errors='replace')
            
            date_bytes = envelope.get((1, 'Date'), b'')[0][0]
            date = decode_header(date_bytes)[0][0].decode('utf-8', errors='replace')
            
            print(f"\n{'='*60}")
            print(f"Тема: {subject}")
            print(f"От: {sender}")
            print(f"Дата: {date}")
            print(f"{'='*60}\n")
            
            # Получаем тело письма
            status, body = mail.fetch(str(email_id), '(BODY[HEADER.FIELDS (SUBJECT FROM DATE)] INTERNALDATE)')
            print(body[0][1].decode('utf-8', errors='replace'))
            
            mail.logout()
            
        except Exception as e:
            print(f"❌ Ошибка чтения письма: {e}")
    
    def send_email(self, to_addr, subject, body):
        """Отправка email"""
        try:
            msg = MIMEMultipart()
            msg['From'] = self.config['email']
            msg['To'] = to_addr
            msg['Subject'] = Header(subject, 'utf-8')
            
            msg.attach(MIMEText(body, 'plain', 'utf-8'))
            
            context = ssl.create_default_context()
            smtp = smtplib.SMTP(self.config.get('smtp_host', 'smtp.gmail.com'), 
                               self.config.get('smtp_port', 587), timeout=10)
            smtp.ehlo()
            smtp.starttls(context=context)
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
    
    connector = GmailConnector()
    
    parser = argparse.ArgumentParser(description='Gmail Mail Connector')
    parser.add_argument('--command', choices=['test', 'list-folders', 'list-emails', 'read', 'send'], 
                       required=True, help='Команда')
    parser.add_argument('--folder', help='Папка для list-emails (по умолчанию INBOX)')
    parser.add_argument('--id', help='ID письма для read')
    parser.add_argument('--to', help='Получатель для send')
    parser.add_argument('--subject', help='Тема для send')
    parser.add_argument('--body', help='Тело письма для send')
    
    args = parser.parse_args()
    
    if args.command == 'test':
        print(f"\n{'='*60}")
        print("Тест подключения к Gmail")
        print(f"{'='*60}\n")
        success = connector.test_connection()
        print(f"\nРезультат: {'✅ УСПЕШНО' if success else '❌ ОШИБКА'}\n")
    
    elif args.command == 'list-folders':
        folders = connector.list_folders()
    
    elif args.command == 'list-emails':
        folder = args.folder or 'INBOX'
        connector.list_emails(folder)
    
    elif args.command == 'read':
        if not args.id:
            print("❌ Требуется --id")
            return
        connector.read_email(args.id)
    
    elif args.command == 'send':
        if not all([args.to, args.subject, args.body]):
            print("❌ Требуется --to, --subject и --body")
            return
        connector.send_email(args.to, args.subject, args.body)


if __name__ == '__main__':
    main()
