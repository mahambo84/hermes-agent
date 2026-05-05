#!/usr/bin/env python3
"""Обновление пароля Gmail в .env файле через Python"""
import sys

ENV_FILE = '/home/maksim/.hermes/.env'
NEW_PASSWORD = 'gdmetzprshnsspyj'

# Читаем файл
try:
    with open(ENV_FILE, 'r') as f:
        content = f.read()
    
    # Считаем вхождения
    count = content.count('GMAIL_APP_PASSWORD=***')
    print(f'Найдено {count} вхождений GMAIL_APP_PASSWORD=***')
    
    if count == 0:
        print('Пароль уже обновлён или не найден!')
        sys.exit(0)
    
    # Заменяем все вхождения
    new_content = content.replace('GMAIL_APP_PASSWORD=***', f'GMAIL_APP_PASSWORD={NEW_PASSWORD}')
    
    # Записываем обратно
    with open(ENV_FILE, 'w') as f:
        f.write(new_content)
    
    print(f'✅ Успешно обновлено {ENV_FILE}')
    print(f'   Пароль Gmail: {NEW_PASSWORD}')
    
except Exception as e:
    print(f'❌ Ошибка: {e}')
    import traceback
    traceback.print_exc()
    sys.exit(1)
