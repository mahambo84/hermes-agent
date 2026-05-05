#!/usr/bin/env python3
"""
Извлечение всех URL источников для военно-политического дайджеста
"""

import json
import re
from pathlib import Path
from datetime import datetime

CATALOG_FILE = Path("/home/maksim/.hermes/digest/source_catalog_merged.json")
OUTPUT_FILE = Path("/home/maksim/.hermes/digest/output/sources_urls.txt")

def extract_urls_from_yaml(yaml_text):
    """Извлекает URL из YAML-текста источника."""
    urls = []
    
    # Ищем url: поле
    url_matches = re.findall(r'url:\s*["\']?([^"\n]+)["\']?', yaml_text)
    urls.extend(url_matches)
    
    # Ищем telegram_handle для Telegram каналов
    tg_matches = re.findall(r'telegram_handle:\s*["\']?@(\S+)["\']?', yaml_text)
    for handle in tg_matches:
        urls.append(f"https://t.me/s/{handle}")
    
    return urls if urls else [None]

def main():
    """Основная функция."""
    print("=" * 70)
    print("ИЗВЛЕЧЕНИЕ URL ИСТОЧНИКОВ ДЛЯ ДАЙДЖЕСТА")
    print("=" * 70)
    
    # Загружаем каталог
    with open(CATALOG_FILE, 'r', encoding='utf-8') as f:
        catalog = json.load(f)
    
    # Группируем источники по классам
    sources_by_class = {'C1': [], 'C2': [], 'C3': [], 'C4': [], 'C5': []}
    
    for source in catalog:
        cls = source.get('class', 'Unknown')
        if cls in sources_by_class:
            entry_text = source.get('entry', '')
            urls = extract_urls_from_yaml(entry_text)
            
            source_info = {
                'id': source.get('id'),
                'name': '',
                'urls': urls,
                'class': cls
            }
            
            # Извлекаем название
            name_match = re.search(r'name:\s*["\']?([^"\n]+)["\']?', entry_text)
            if name_match:
                source_info['name'] = name_match.group(1).strip()
            
            sources_by_class[cls].append(source_info)
    
    # Формируем вывод
    output_lines = []
    output_lines.append("=" * 80)
    output_lines.append("URL ИСТОЧНИКОВ ДЛЯ ВОЕННО-ПОЛИТИЧЕСКОГО ДАЙДЖЕСТА")
    output_lines.append(f"Дата генерации: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    output_lines.append("=" * 80)
    
    # C1 - Официальные источники
    output_lines.append("\n📌 C1 — ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ (High Reliability)")
    output_lines.append("-" * 60)
    for source_dict in sources_by_class['C1']:
        urls = source_dict['urls']
        name = source_dict['name'] or 'N/A'
        if urls and urls[0]:
            for url in urls:
                output_lines.append(f"• {name}: {url}")
    
    # C2 - Проверенные СМИ
    output_lines.append("\n📌 C2 — ПРОВЕРЕННЫЕ СМИ (Verified Media)")
    output_lines.append("-" * 60)
    for source_dict in sources_by_class['C2']:
        urls = source_dict['urls']
        name = source_dict['name'] or 'N/A'
        if urls and urls[0]:
            for url in urls:
                output_lines.append(f"• {name}: {url}")
    
    # C3 - Аналитика
    output_lines.append("\n📌 C3 — АНАЛИТИЧЕСКИЕ ИСТОЧНИКИ (Analytics)")
    output_lines.append("-" * 60)
    for source_dict in sources_by_class['C3']:
        urls = source_dict['urls']
        name = source_dict['name'] or 'N/A'
        if urls and urls[0]:
            for url in urls:
                output_lines.append(f"• {name}: {url}")
    
    # C4 - Специализированные
    output_lines.append("\n📌 C4 — СПЕЦИАЛИЗИРОВАННЫЕ ИСТОЧНИКИ (Specialized)")
    output_lines.append("-" * 60)
    for source_dict in sources_by_class['C4']:
        urls = source_dict['urls']
        name = source_dict['name'] or 'N/A'
        if urls and urls[0]:
            for url in urls:
                output_lines.append(f"• {name}: {url}")
    
    # C5 - Трекинг
    output_lines.append("\n📌 C5 — ТРЕКИНГ-СЕРВИСЫ (Tracking)")
    output_lines.append("-" * 60)
    for source_dict in sources_by_class['C5']:
        urls = source_dict['urls']
        name = source_dict['name'] or 'N/A'
        if urls and urls[0]:
            for url in urls:
                output_lines.append(f"• {name}: {url}")
    
    # Итого
    total_urls = 0
    for cls_sources in sources_by_class.values():
        for source_dict in cls_sources:
            urls = source_dict['urls']
            valid_urls = [u for u in urls if u]
            total_urls += len(valid_urls)
    
    output_lines.append("\n" + "=" * 80)
    output_lines.append(f"ВСЕГО URL: {total_urls}")
    output_lines.append("=" * 80)
    
    # Сохраняем в файл
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write('\n'.join(output_lines))
    
    print(f"\n✅ Результаты сохранены в: {OUTPUT_FILE}")
    print(f"📊 Всего URL источников: {total_urls}")

if __name__ == "__main__":
    main()
