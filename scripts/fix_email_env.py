#!/usr/bin/env python3
"""Обновление пароля Gmail в .env файле"""
import os

ENV_FILE = '/home/maksim/.hermes/.env'
NEW_PASSWORD = 'gdmetzprshnsspyj'

# Читаем текущий файл
with open(ENV_FILE, 'r') as f:
    lines = f.readlines()

# Обновляем пароль и добавляем недостающие настройки
new_lines = []
for line in lines:
    stripped = line.strip()
    
    # Обновляем EMAIL_PASSWORD (если есть)
    if stripped.startswith('EMAIL_PASSWORD='):
        new_lines.append(f'GMAIL_APP_PASSWORD={NEW_PASSWORD}\n')
        continue
    
    # Добавляем недостающие настройки после EMAIL_SMTP_HOST
    if stripped == 'EMAIL_SMTP_HOST=smtp.gmail.com':
        new_lines.append(line)
        new_lines.append('EMAIL_SMTP_PORT=587\n')
        new_lines.append('EMAIL_POLL_INTERVAL=15\n')
        new_lines.append('EMAIL_ALLOWED_USERS=hramof@gmail.com\n')
        new_lines.append('EMAIL_HOME_ADDRESS=hramof@gmail.com\n')
        continue
    
    new_lines.append(line)

# Записываем обратно
with open(ENV_FILE, 'w') as f:
    f.writelines(new_lines)

print(f'✅ Пароль Gmail обновлён в {ENV_FILE}')
print(f'   GMAIL_APP_PASSWORD={NEW_PASSWORD}')
