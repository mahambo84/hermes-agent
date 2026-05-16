#!/usr/bin/env python3
"""
Автоматическое добавление африканских источников в sources.yaml
Дата: 2026-05-15
"""

import yaml
from datetime import datetime
import re

# Новые RSS-источники
new_rss_sources = [
    {
        "id": "lenouveaureporter_politique",
        "name": "Le Nouveau Reporter (Politique)",
        "url": "https://lenouveaureporter.com/feed/",
        "type": "rss",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Политические новости Того"
    },
    {
        "id": "ecofinagency_main",
        "name": "Ecofin Agency",
        "url": "https://www.ecofinagency.com/component/obrss/agency",
        "base_url": "https://www.ecofinagency.com",
        "type": "rss",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Финансово-экономические новости Того"
    },
    {
        "id": "icilome_main",
        "name": "Icilome",
        "url": "https://icilome.com/feed/",
        "type": "rss",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Информационный портал Того"
    },
    {
        "id": "africacdc_main",
        "name": "Africa CDC",
        "url": "https://africacdc.org/feed/",
        "type": "rss",
        "region": "Global/Africa",
        "direction": "official",
        "class": "C2",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "vpn_first",
        "fetch_profile": "static_http",
        "early_signal": True,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Африканский центр по контролю заболеваний"
    },
    {
        "id": "impulsradioafrica_main",
        "name": "Impuls Radio Africa",
        "url": "https://impulsradioafrica.online/feed/",
        "type": "rss",
        "region": "Global/Africa",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Пан-африканская радио-медиа платформа"
    },
    {
        "id": "imnews_main",
        "name": "ImNews",
        "url": "https://imnews.impulsradioafrica.online/feed/",
        "type": "rss",
        "region": "Global/Africa",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Новостной сервис Impuls Radio Africa"
    },
    {
        "id": "republiquetogolaise_official",
        "name": "République Togolaise (Official)",
        "url": "https://www.republiquetogolaise.tg/com-obrss/feed/3-feed-rtg-cedeao/feed",
        "base_url": "https://www.republiquetogolaise.tg",
        "type": "rss",
        "region": "Africa/West/Togo",
        "direction": "official",
        "class": "C1",
        "access_profile": "open",
        "collection_mode": "rss",
        "fallback_mode": "browser_first",
        "fetch_profile": "static_http",
        "early_signal": True,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Официальный государственный портал Того"
    }
]

# Новые веб-источники
new_web_sources = [
    {
        "id": "togobreakingnews_main",
        "name": "Togo Breaking News",
        "url": "https://togobreakingnews.info/",
        "type": "website",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "http",
        "fallback_mode": "browser_first",
        "fetch_profile": "playwright_stealth",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Новостной портал Того (требует browser-fallback)"
    },
    {
        "id": "republiquetogo_main",
        "name": "République Togolaise",
        "url": "https://www.republicoftogo.com/",
        "type": "website",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "http",
        "fallback_mode": "browser_first",
        "fetch_profile": "playwright_stealth",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Информационный портал Того (требует browser-fallback)"
    },
    {
        "id": "togofirst_main",
        "name": "Togo First",
        "url": "https://www.togofirst.com/en",
        "type": "website",
        "region": "Africa/West/Togo",
        "direction": "media",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "http",
        "fallback_mode": "browser_first",
        "fetch_profile": "playwright_stealth",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Новостной портал Того (требует browser-fallback)"
    },
    {
        "id": "newsnow_us",
        "name": "NewsNow US",
        "url": "https://www.newsnow.com/us/",
        "type": "website",
        "region": "Global",
        "direction": "aggregator",
        "class": "C3",
        "access_profile": "open",
        "collection_mode": "http",
        "fallback_mode": "browser_first",
        "fetch_profile": "playwright_stealth",
        "early_signal": False,
        "historical_usage": 0.5,
        "verification_success": 0.5,
        "notes": "Агрегатор новостей (требует ручного выбора под-источников)"
    }
]

# Читаем текущий sources.yaml
with open('/home/maksim/.hermes/digest/sources.yaml', 'r') as f:
    content = f.read()

print("✅ Файл sources.yaml найден")
print(f"   Размер файла: {len(content)} байт")
print(f"   Строк: {content.count(chr(10))}")

# Парсим YAML через PyYAML (без регулярных выражений)
try:
    data = yaml.safe_load(content)
    print("\n✅ YAML успешно распарсен")
    
    # Получаем текущие метадаты
    current_metadata = data.get('metadata', {})
    new_total_sources = current_metadata.get('total_sources', 0) + len(new_rss_sources) + len(new_web_sources)
    new_rss_count = current_metadata.get('by_type', {}).get('rss', 0) + len(new_rss_sources)
    new_website_count = current_metadata.get('by_type', {}).get('website', 0) + len(new_web_sources)
    
    print(f"\n📊 Новые метадаты:")
    print(f"   total_sources: {current_metadata.get('total_sources', 0)} → {new_total_sources}")
    print(f"   rss: {current_metadata.get('by_type', {}).get('rss', 0)} → {new_rss_count}")
    print(f"   website: {current_metadata.get('by_type', {}).get('website', 0)} → {new_website_count}")
    
except Exception as e:
    print(f"\n⚠️  Парсинг YAML не удался: {e}")
    # Используем fallback - считаем метадаты вручную
    import re
    metadata_match = re.search(r'total_sources:\s*(\d+)', content)
    if metadata_match:
        current_total = int(metadata_match.group(1))
        new_total_sources = current_total + len(new_rss_sources) + len(new_web_sources)
        print(f"   total_sources (fallback): {current_total} → {new_total_sources}")

# Формируем историю изменений
history_entry_lines = [f"  - date: {datetime.now().strftime('%Y-%m-%d')}"]
history_entry_lines.append("    action: added_african_sources_togo")
history_entry_lines.append("    added_ids:")

for src in new_rss_sources + new_web_sources:
    history_entry_lines.append(f"    - {src['id']}")

reason = "Добавлены 11 новых источников из Того и Африки: 7 RSS-каналов (Le Nouveau Reporter, Ecofin Agency, Icilome, Africa CDC, Impuls Radio Africa, ImNews, République Togolaise) и 4 веб-источника (Togo Breaking News, République Togolaise, Togo First, NewsNow US) для улучшения географического покрытия Западной Африки"
history_entry_lines.append(f"    reason: '{reason}'")

# Вставляем историю изменений в sources.yaml
insert_marker = "cleanup_history:"
insert_pos = content.find(insert_marker)
if insert_pos != -1:
    # Находим начало следующего entry (после cleanup_history:)
    next_entry_start = content.find("\n  - date:", insert_pos + len(insert_marker))
    if next_entry_start == -1:
        # Если больше нет entries, вставляем в конец перед source_catalog
        source_catalog_pos = content.find("source_catalog:")
        if source_catalog_pos != -1:
            insert_pos = source_catalog_pos
        else:
            insert_pos = len(content)
    
    # Вставляем новый entry
    new_entry_text = "\n".join(history_entry_lines) + "\n"
    content = content[:insert_pos] + new_entry_text + content[insert_pos:]
    print(f"\n✅ История изменений добавлена в sources.yaml")

# Добавляем источники в source_catalog
print("\n📝 Добавление источников в source_catalog...")

# Находим конец файла (последний источник)
last_source_match = re.search(r'(- id: .*\n.*verification_success: 0\.5\n)', content, re.DOTALL)
if last_source_match:
    # Вставляем новые источники перед последним переносом строки в конце файла
    new_sources_section_lines = []
    
    for i, src in enumerate(new_rss_sources):
        source_yaml_lines = [
            f"- id: {src['id']}",
            f"  name: {src['name']}",
            f"  url: {src['url']}",
            f"  type: {src['type']}",
            f"  region: {src['region']}",
            f"  direction: {src['direction']}",
            f"  class: {src['class']}",
            f"  access_profile: {src['access_profile']}",
            f"  collection_mode: {src['collection_mode']}",
            f"  fallback_mode: {src['fallback_mode']}",
            f"  fetch_profile: {src['fetch_profile']}",
            f"  early_signal: {str(src['early_signal']).lower()}",
            f"  historical_usage: {src['historical_usage']}",
            f"  verification_success: {src['verification_success']}",
            f"  notes: '{src['notes']}'"
        ]
        new_sources_section_lines.extend(source_yaml_lines)
    
    for src in new_web_sources:
        source_yaml_lines = [
            f"- id: {src['id']}",
            f"  name: {src['name']}",
            f"  url: {src['url']}",
            f"  type: {src['type']}",
            f"  region: {src['region']}",
            f"  direction: {src['direction']}",
            f"  class: {src['class']}",
            f"  access_profile: {src['access_profile']}",
            f"  collection_mode: {src['collection_mode']}",
            f"  fallback_mode: {src['fallback_mode']}",
            f"  fetch_profile: {src['fetch_profile']}",
            f"  early_signal: {str(src['early_signal']).lower()}",
            f"  historical_usage: {src['historical_usage']}",
            f"  verification_success: {src['verification_success']}",
            f"  notes: '{src['notes']}'"
        ]
        new_sources_section_lines.extend(source_yaml_lines)
    
    # Добавляем разделитель перед новыми источниками
    if new_sources_section_lines:
        content = content.rstrip() + "\n\n" + "\n".join(new_sources_section_lines)
        
        with open('/home/maksim/.hermes/digest/sources.yaml', 'w') as f:
            f.write(content)
        
        print(f"✅ Добавлено {len(new_rss_sources)} RSS-источников и {len(new_web_sources)} веб-источников")

print("\n" + "=" * 80)
print("ДОБАВЛЕНИЕ ИСТОЧНИКОВ ЗАВЕРШЕНО!")
print("=" * 80)
print(f"\n📈 Обновлённые метадаты:")
print(f"   total_sources: {current_metadata.get('total_sources', 0)} → {new_total_sources}")
print(f"   rss: {current_metadata.get('by_type', {}).get('rss', 0)} → {new_rss_count}")
print(f"   website: {current_metadata.get('by_type', {}).get('website', 0)} → {new_website_count}")
