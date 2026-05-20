#!/usr/bin/env python3
"""
Обновление динамического словаря ключевых слов для военно-политического дайджеста.
Извлекает темы с NewsNow и TASS, формирует словарь, применяет к конфигурации.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import List

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

# Определяем директорию runtime
RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")


def extract_keywords_from_url(url: str, max_articles: int = 50) -> List[str]:
    """Извлекает ключевые слова с URL через Playwright."""
    print(f"  [INFO] Обработка: {url}")
    
    all_keywords = []
    
    try:
        from playwright.sync_api import sync_playwright
        
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080}
            )
            page = context.new_page()
            
            # Навигация с задержкой для инициализации JS
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
            except Exception as e:
                print(f"    [WARN] Ошибка при загрузке страницы: {e}")
                browser.close()
                return []
            
            # Ждём загрузки контента
            page.wait_for_timeout(3000)
            
            html = page.content()
            
            # Инициализация переменных перед использованием
            headings: List[str] = []
            news_blocks: List[str] = []
            
            # Альтернатива 1: ищем div-заголовки (NewsNow)
            headings = re.findall(r'<div[^>]*class=["\'](?:main|headline|title)["\']>(.*?)</div>', html, re.IGNORECASE | re.DOTALL) or []
            
            if not headings:
                print("    [WARN] Div-заголовки не найдены, пробуем span")
                
                # Альтернатива 2: ищем в span с классами заголовков
                heading_spans = re.findall(r'(?:class=["\'].*?(?:headline|title)["\']|<span).*?(?:<a[^>]*>)(.*?)</a>', html, re.IGNORECASE | re.DOTALL) or []
                
                if not heading_spans:
                    print("    [WARN] Span-заголовки не найдены, пробуем все ссылки")
                    
                    # Альтернатива 3: ищем все ссылки с текстом (fallback)
                    links = re.findall(r'<a[^>]*>(.*?)</a>', html, re.IGNORECASE) or []
                    
                    if not links:
                        print("    [ERROR] Не найдено заголовков новостей")
                        browser.close()
                        return []
                    
                    news_blocks = links
            else:
                # Если div-заголовки найдены, используем их
                news_blocks = headings
            
            # Объединяем все источники заголовков (теперь переменные гарантированно инициализированы)
            all_headings = headings + news_blocks
            
            # Очистка и фильтрация заголовков
            keywords = []
            
            for block in all_headings[:max_articles]:
                clean = re.sub(r'[<>\"\\x00-\\x1F]', '', block).strip()
                clean = re.sub(r'\\s+', ' ', clean)  # Убираем лишние пробелы
                clean = clean.strip('.')  # Убираем точки в начале/конце
                
                if len(clean) > 3 and len(clean) < 150:
                    keywords.append(clean.lower())
            
            print(f"    [OK] Найдено {len(keywords)} заголовков")
            
            browser.close()
            return list(set(keywords))
    
    except Exception as e:
        print(f"    [ERROR] Ошибка при сборе: {e}")
        import traceback
        traceback.print_exc()
        return []


def main():
    """Основная функция обновления словаря."""
    print("=" * 60)
    print("Обновление динамического словаря ключевых слов (Playwright)")
    print(f"Время запуска: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    
    # URL для сбора ключевых слов
    newsnow_url = "https://www.newsnow.co.uk/h/"
    tass_url = "https://tass.ru/mezhdunarodnaya-panorama"
    
    # Извлекаем ключевые слова с NewsNow
    print("\n[STAGE 1] Сбор ключевых слов с NewsNow...")
    newsnow_keywords = extract_keywords_from_url(newsnow_url, max_articles=50)
    print(f"  [RESULT] NewsNow: {len(newsnow_keywords)} уникальных заголовков")
    
    # Извлекаем ключевые слова с TASS (международная панорама)
    print("\n[STAGE 2] Сбор ключевых слов с TASS (Международная панорама)...")
    tass_keywords = extract_keywords_from_url(tass_url, max_articles=50)
    print(f"  [RESULT] TASS: {len(tass_keywords)} уникальных заголовков")
    
    # Объединяем и дедуплицируем
    all_keywords = list(set(newsnow_keywords + tass_keywords))
    print(f"\n[STAGE 3] Дедупликация...")
    print(f"  [RESULT] Всего уникальных ключевых слов: {len(all_keywords)}")
    
    # Сортируем по частоте появления (простая эвристика)
    keyword_counts = {}
    for kw in newsnow_keywords + tass_keywords:
        keyword_counts[kw] = keyword_counts.get(kw, 0) + 1
    
    sorted_keywords = sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
    top_keywords = [kw for kw, count in sorted_keywords[:100]]
    
    print(f"\n[STAGE 4] Топ-100 ключевых слов:")
    for i, kw in enumerate(top_keywords[:100], 1):
        if len(str(i)) > 2:
            print(f"  {i}. {kw}")
        else:
            print(f"  {i:2}. {kw} (встречено: {keyword_counts[kw]} раз)")
    
    # Сохраняем новый словарь
    new_dict = {
        "version": datetime.now().strftime("%Y.%m.%d"),
        "updated_at": datetime.now().isoformat(),
        "sources_processed": ["newsnow.co.uk", "tass.ru"],
        "keywords": top_keywords,
        "total_keywords": len(top_keywords),
        "collection_method": "playwright_chromium"
    }
    
    # Сохраняем промежуточный результат в runtime
    runtime_dir = Path(RUNTIME_DIR)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    
    dict_snapshot_path = runtime_dir / "dynamic_keywords_snapshot.json"
    with open(dict_snapshot_path, 'w', encoding='utf-8') as f:
        json.dump(new_dict, f, ensure_ascii=False, indent=2)
    
    print(f"\n[STAGE 5] Сохранение промежуточного результата...")
    print(f"  [PATH] {dict_snapshot_path}")
    
    # Проверяем существующий конфиг словаря
    dict_config_path = Path("/home/maksim/.hermes/digest/dynamic_keywords.json")
    if dict_config_path.exists():
        with open(dict_config_path, 'r', encoding='utf-8') as f:
            existing_dict = json.load(f)
        
        existing_version = existing_dict.get("version", "unknown")
        existing_keywords_count = len(existing_dict.get("keywords", []))
        
        print(f"\n[STAGE 6] Текущий словарь содержит {existing_keywords_count} слов")
        print(f"  [INFO] Версия: {existing_version}")
        
        # Фильтруем новые слова (не было в старой версии)
        existing_set = set(existing_dict.get("keywords", []))
        new_keywords = [kw for kw in top_keywords if kw not in existing_set]
        
        print(f"  [INFO] Новых ключевых слов: {len(new_keywords)}")
        
        # Обновляем существующий словарь
        updated_keywords = existing_dict.get("keywords", []) + new_keywords
        updated_dict = {
            "version": new_dict["version"],
            "updated_at": new_dict["updated_at"],
            "sources_processed": new_dict["sources_processed"],
            "keywords": updated_keywords,
            "total_keywords": len(updated_keywords),
            "collection_method": new_dict["collection_method"],
            "last_update_note": f"Обновлено из NewsNow и TASS через Playwright. Новые слова: {len(new_keywords)}"
        }
        
        with open(dict_config_path, 'w', encoding='utf-8') as f:
            json.dump(updated_dict, f, ensure_ascii=False, indent=2)
        
        print(f"[OK] Словарь обновлён. Всего слов: {len(updated_keywords)}")
    else:
        # Создаём новый словарь
        with open(dict_config_path, 'w', encoding='utf-8') as f:
            json.dump(new_dict, f, ensure_ascii=False, indent=2)
        
        print(f"[OK] Новый словарь создан. Всего слов: {len(top_keywords)}")
    
    # Сохраняем отчёт в runtime
    report_path = runtime_dir / "dynamic_keywords_report.json"
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump({
            "newsnow_count": len(newsnow_keywords),
            "tass_count": len(tass_keywords),
            "total_unique": len(all_keywords),
            "new_keywords_added": len(new_keywords),
            "timestamp": datetime.now().isoformat()
        }, f, ensure_ascii=False, indent=2)
    
    print(f"\n[STAGE 7] Отчёт сохранён в {report_path}")
    
    print("\n" + "=" * 60)
    print("ИТОГОВЫЙ ОТЧЁТ")
    print("=" * 60)
    print(f"NewsNow заголовков: {len(newsnow_keywords)}")
    print(f"TASS заголовков: {len(tass_keywords)}")
    print(f"Всего уникальных слов: {len(all_keywords)}")
    print(f"Новых ключевых слов: {len(new_keywords)}")
    print(f"Топ-100 для словаря: {len(top_keywords)}")
    print(f"Словарь обновлён до версии: {new_dict['version']}")
    print(f"Промежуточный результат: {dict_snapshot_path}")
    print(f"Активный словарь: {dict_config_path}")
    print(f"Отчёт: {report_path}")
    print("\n[OK] Обновление завершено успешно!")
    print("=" * 60)


if __name__ == "__main__":
    main()
