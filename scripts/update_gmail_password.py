#!/usr/bin/env python3
"""Обновление пароля Gmail в .env файле"""
import subprocess
import sys

ENV_FILE = '/home/maksim/.hermes/.env'
NEW_PASSWORD = 'gdmetzprshnsspyj'

# Используем sed через subprocess
result = subprocess.run(
    ['sed', '-i', f"s/GMAIL_APP_PASSWORD=\*\*$/GMAIL_APP_PASSWORD={NEW_PASSWORD}/g", ENV_FILE],
    capture_output=True,
    text=True
)

if result.returncode == 0:
    print(f'✅ Успешно обновлено {ENV_FILE}')
    print(f'   Пароль Gmail: {NEW_PASSWORD}')
else:
    print(f'❌ Ошибка sed: {result.stderr}')
    sys.exit(1)
