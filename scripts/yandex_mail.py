#!/usr/bin/env python3
"""
Yandex Mail IMAP/SMTP connector for Hermes Agent
Подключение к Yandex Mail через IMAP (чтение) и SMTP (отправка)
"""
import sys
import os
import socket

# Добавляем путь к hermes_constants
sys.path.insert(0, '/home/maksim/.hermes/hermes-agent')

import imaplib
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formataddr

# Настройки Yandex Mail
YANDEX_USER = "mhramov@yandex.ru"
YANDEX_APP_PASSWORD = "pbmyeftuvefbxtdi"
IMAP_SERVER = "imap.mail.yandex.ru"
IMAP_PORT = 993
SMTP_SERVER = "smtp.mail.yandex.ru"
SMTP_PORT = 465

def test_dns(host, port):
    """Проверить доступность хоста"""
    try:
        socket.create_connection((host, port), timeout=5)
        return True, f"{host}:{port} доступен"
    except Exception as e:
        return False, str(e)

def connect_imap():
    """Подключение к Yandex Mail через IMAP"""
    print(f"Подключение к {YANDEX_USER}...")
    
    # Сначала проверяем DNS
    success, msg = test_dns(IMAP_SERVER, IMAP_PORT)
    if not success:
        print(f"⚠️  DNS проблема: {msg}")
        print("Попытка использовать альтернативный сервер...")
        # Пробуем с явным указанием SSL
        try:
            mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT, timeout=10)
        except Exception as e2:
            print(f"❌ Ошибка подключения: {e2}")
            return None
    
    # Создаем соединение
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT, timeout=10)
        
        # Авторизация
        mail.login(YANDEX_USER, YANDEX_APP_PASSWORD)
        print("✅ Успешно подключено к Yandex Mail (IMAP)")
        return mail
    except Exception as e:
        print(f"❌ Ошибка подключения: {e}")
        return None

def list_folders(mail):
    """Получить список папок"""
    print("\n📁 Доступные папки:")
    status, folders = mail.list()
    for folder in folders:
        folder_data = folder.decode().split('"')
        if len(folder_data) >= 3:
            flags = folder_data[2] if len(folder_data) > 2 else ""
            print(f"  - {folder_data[1]} ({flags})")

def list_emails(mail, folder="INBOX"):
    """Получить список писем"""
    print(f"\n📧 Письма в папке '{folder}':")
    
    status, messages = mail.search(None, "ALL")
    
    if status != "OK":
        print("❌ Ошибка получения списка писем")
        return
    
    email_ids = messages[0].split()
    print(f"Найдено {len(email_ids)} писем\n")
    
    # Показать последние 20 писем
    for i in reversed(email_ids[-20:]):
        status, msg_data = mail.fetch(i, "(RFC822.HEADER)")
        if status == "OK":
            email = msg_data[0][1]
            headers = email.decode()
            
            # Парсим заголовки
            lines = headers.split('\r\n')
            subject = ""
            from_addr = ""
            to_addr = ""
            date_str = ""
            
            for line in lines[:30]:  # Первые 30 строк
                if line.lower().startswith('subject:'):
                    subject = line[8:].strip()
                elif line.lower().startswith('from:'):
                    from_addr = line[5:].strip()
                elif line.lower().startswith('to:'):
                    to_addr = line[3:].strip()
                elif line.lower().startswith('date:'):
                    date_str = line[5:].strip()
            
            print(f"ID: {i.decode()}")
            print(f"  От: {from_addr}")
            print(f"  Кому: {to_addr}")
            print(f"  Тема: {subject}")
            if date_str:
                print(f"  Дата: {date_str}")
            print()

def read_email(mail, email_id):
    """Читать письмо"""
    print(f"\n📖 Чтение письма ID: {email_id}")
    
    status, msg_data = mail.fetch(email_id, "(RFC822)")
    
    if status == "OK":
        email_raw = msg_data[0][1]
        email = email_raw.decode('utf-8', errors='ignore')
        
        # Парсим заголовки
        lines = email.split('\r\n')
        subject = ""
        from_addr = ""
        to_addr = ""
        date_str = ""
        body = ""
        
        in_body = False
        for line in lines:
            if line == '':
                in_body = True
                continue
            
            if not in_body:
                if line.lower().startswith('subject:'):
                    subject = line[8:].strip()
                elif line.lower().startswith('from:'):
                    from_addr = line[5:].strip()
                elif line.lower().startswith('to:'):
                    to_addr = line[3:].strip()
                elif line.lower().startswith('date:'):
                    date_str = line[5:].strip()
            else:
                body += line + '\n'
        
        print(f"Тема: {subject}")
        print(f"От: {from_addr}")
        print(f"Кому: {to_addr}")
        if date_str:
            print(f"Дата: {date_str}")
        print("\n--- Тело письма ---")
        print(body[:2000])  # Ограничиваем вывод
        print("...")

def send_email(subject, body, to_address=None, from_address=None):
    """Отправить письмо через SMTP"""
    if not to_address:
        to_address = YANDEX_USER
    
    if not from_address:
        from_address = YANDEX_USER
    
    # Создаем сообщение
    msg = MIMEMultipart()
    msg['From'] = Header(from_address)
    msg['To'] = Header(to_address)
    msg['Subject'] = Header(subject, 'utf-8')
    
    msg.attach(MIMEText(body, 'plain', 'utf-8'))
    
    # Подключение к SMTP
    print(f"Отправка письма на {to_address}...")
    
    context = ssl.create_default_context()
    
    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(YANDEX_USER, YANDEX_APP_PASSWORD)
        
        # Отправка
        server.send_message(msg)
        server.quit()
        
        print(f"✅ Письмо отправлено на {to_address}")
        return True
    except Exception as e:
        print(f"❌ Ошибка отправки: {e}")
        return False

def main():
    """Основная функция"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Yandex Mail IMAP/SMTP Connector")
    subparsers = parser.add_subparsers(dest="command", help="Команды")
    
    # Команда list
    list_parser = subparsers.add_parser("list", help="Показать список писем")
    list_parser.add_argument("--folder", default="INBOX", help="Папка для просмотра")
    
    # Команда read
    read_parser = subparsers.add_parser("read", help="Читать письмо")
    read_parser.add_argument("email_id", help="ID письма")
    
    # Команда send
    send_parser = subparsers.add_parser("send", help="Отправить письмо")
    send_parser.add_argument("--to", default=YANDEX_USER, help="Получатель")
    send_parser.add_argument("--from", dest="from_address", default=YANDEX_USER, help="Отправитель")
    send_parser.add_argument("--subject", required=True, help="Тема письма")
    send_parser.add_argument("--body", required=True, help="Тело письма")
    
    # Команда folders
    subparsers.add_parser("folders", help="Показать папки")
    
    args = parser.parse_args()
    
    if not args.command:
        print("Yandex Mail Connector")
        print("Использование:")
        print("  himalaya list [--folder INBOX]      - показать список писем")
        print("  himalaya read <email_id>            - прочитать письмо")
        print("  himalaya send --to <addr> --subject <subj> --body <msg>")
        print("  himalaya folders                    - показать папки")
        return
    
    # Подключаемся к IMAP
    mail = connect_imap()
    if not mail:
        sys.exit(1)
    
    try:
        if args.command == "list":
            list_emails(mail, args.folder)
        
        elif args.command == "read":
            read_email(mail, args.email_id)
        
        elif args.command == "folders":
            list_folders(mail)
        
        elif args.command == "send":
            send_email(args.subject, args.body, args.to, args.from_address)
    
    finally:
        mail.close()
        mail.logout()

if __name__ == "__main__":
    main()
