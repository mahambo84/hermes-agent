#!/usr/bin/env python3
"""
Military Digest - Военно-политическая сводка
Использует browser tools и RSS для сбора новостей
"""

from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys

# Добавляем путь к скриптам
sys.path.insert(0, str(Path("/home/maksim/.hermes/digest/scripts")))

def parse_telegram_with_browser(url):
    """Парсит Telegram канал через browser tools."""
    posts = []
    
    try:
        # Загружаем страницу через browser_navigate
        from hermes_tools import browser_navigate, browser_snapshot
        
        browser_navigate(url)
        snapshot = browser_snapshot()
        
        # Извлекаем посты из snapshot
        lines = snapshot.split('\n')
        
        for line in lines:
            # Ищем посты - generic -> image -> link с StaticText (основной текст поста)
            if 'image' in line and 'link' in line and 'StaticText' in line:
                # Извлекаем текст поста
                text_match = re.search(r'StaticText "([^"]+)"', line)
                if text_match and len(text_match.group(1)) > 20:
                    text = text_match.group(1)
                    
                    # Проверяем, есть ли время публикации
                    time_match = re.search(r'link "(\\d{1,2}:\\d{2})"', line)
                    time_str = time_match.group(1) if time_match else datetime.now().strftime('%H:%M')
                    
                    posts.append({
                        'text': text[:500],
                        'time': time_str,
                        'source': url.split('/')[-1]
                    })
            
            # Ограничиваем количество постов
            if len(posts) >= 20:
                break
        
        print(f"✅ Найдено {len(posts)} постов на канале")
        
    except Exception as e:
        print(f"❌ Ошибка парсинга {url}: {e}")
    
    return posts

def parse_rss_feed(url):
    """Парсит RSS ленту через browser tools."""
    posts = []
    
    try:
        from hermes_tools import browser_navigate, browser_snapshot
        
        browser_navigate(url)
        snapshot = browser_snapshot()
        
        # Ищем заголовки и ссылки в snapshot
        lines = snapshot.split('\n')
        
        for line in lines:
            if 'link' in line and ('StaticText' in line or 'href' in line):
                # Извлекаем текст
                text_match = re.search(r'StaticText "([^"]+)"', line)
                if text_match:
                    text = text_match.group(1)
                    if len(text) > 20 and len(text) < 500:
                        posts.append({
                            'text': text[:300],
                            'time': datetime.now().strftime('%H:%M'),
                            'source': url.split('/')[-1]
                        })
            
            if len(posts) >= 10:
                break
        
        print(f"✅ Найдено {len(posts)} постов в RSS")
        
    except Exception as e:
        print(f"❌ Ошибка парсинга RSS {url}: {e}")
    
    return posts

def main():
    """Основная функция."""
    print("=" * 70)
    print("🇷🇺 ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА")
    print(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)
    
    # Загружаем каталог источников
    CATALOG_FILE = Path("/home/maksim/.hermes/digest/source_catalog_merged.json")
    with open(CATALOG_FILE, 'r', encoding='utf-8') as f:
        catalog = json.load(f)
    
    print(f"\n📊 Источников в каталоге: {len(catalog)}")
    
    # Разделяем источники по типам
    telegram_channels = []
    rss_feeds = []
    websites = []
    
    for e in catalog:
        text = e.get('entry', '')
        if 'telegram_handle' in text:
            m = re.search(r'telegram_handle:\s*["\']?@(\S+)["\']?', text)
            if m:
                telegram_channels.append({
                    'id': e.get('id'),
                    'url': f"https://t.me/s/{m.group(1)}",
                    'class': e.get('class', 'Unknown')
                })
        elif 'rss' in text.lower():
            rss_feeds.append({
                'id': e.get('id'),
                'url': text,  # RSS URL в тексте
                'class': e.get('class', 'Unknown')
            })
        else:
            websites.append({
                'id': e.get('id'),
                'url': text,
                'class': e.get('class', 'Unknown')
            })
    
    print(f"📱 Telegram каналов: {len(telegram_channels)}")
    print(f"📡 RSS лент: {len(rss_feeds)}")
    print(f"🌐 Веб-сайтов: {len(websites)}")
    
    # Собираем посты из Telegram
    print("\n" + "=" * 70)
    print("📱 ПАРСИНГ TELEGRAM КАНАЛОВ")
    print("=" * 70)
    
    all_posts = []
    for ch in telegram_channels[:10]:  # Проверяем первые 10 для скорости
        posts = parse_telegram_with_browser(ch['url'])
        if posts:
            all_posts.extend(posts)
    
    print(f"\n✅ Всего постов из Telegram: {len(all_posts)}")
    
    # Собираем посты из RSS
    print("\n" + "=" * 70)
    print("📡 ПАРСИНГ RSS ЛЕНТ")
    print("=" * 70)
    
    for feed in rss_feeds:
        posts = parse_rss_feed(feed['url'])
        if posts:
            all_posts.extend(posts)
    
    print(f"\n✅ Всего постов из RSS: {len(all_posts)}")
    
    # Сохраняем результаты
    output_file = Path("/home/maksim/.hermes/digest/output/posts_20260430.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump({
            'timestamp': datetime.now().isoformat(),
            'posts': all_posts,
            'sources': {
                'telegram': len(telegram_channels),
                'rss': len(rss_feeds),
                'websites': len(websites)
            }
        }, f, ensure_ascii=False, indent=2)
    
    print(f"\n📄 Результаты сохранены в: {output_file}")
    print(f"📊 Всего постов собрано: {len(all_posts)}")

if __name__ == "__main__":
    main()
