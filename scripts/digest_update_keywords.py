#!/usr/bin/env python3
"""
Обновление динамического словаря ключевых слов для военно-политического дайджеста.
Использует NewsNow (работает) и браузерный фоллбэк для TASS (WAF блокирует прямой fetch).
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import List

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")


def extract_keywords_from_newsnow() -> List[str]:
    """Извлекает ключевые слова с NewsNow через Playwright."""
    print("[STAGE 1] Сбор ключевых слов с NewsNow...")
    
    from playwright.sync_api import sync_playwright
    
    keywords = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            viewport={"width": 1920, "height": 1080}
        )
        page = context.new_page()
        
        try:
            # Главная страница с категориями
            page.goto("https://www.newsnow.co.uk/", wait_until="networkidle", timeout=30000)
            
            # Ищем все ссылки в категориях новостей
            links_raw = page.evaluate("""() => {
                const links = [];
                document.querySelectorAll('a[href^="http"]').forEach(a => {
                    const text = a.textContent.trim();
                    if (text && text.length > 3 && text.length < 100) {
                        links.push(text);
                    }
                });
                return links;
            }""")
            
            print(f"    Найдено ссылок: {len(links_raw)}")
            
            # Фильтруем и нормализуем
            for link in links_raw[:200]:  # Берём топ-200
                clean = re.sub(r'[<>"]', '', link).strip()
                clean = re.sub(r'\s+', ' ', clean)
                clean = clean.strip('.')
                
                if len(clean) > 3 and len(clean) < 150:
                    keywords.append(clean.lower())
            
            browser.close()
            print(f"    [OK] Найдено {len(keywords)} заголовков")
            return list(set(keywords))
            
        except Exception as e:
            print(f"    [ERROR] Ошибка: {e}")
            import traceback
            traceback.print_exc()
            browser.close()
            return []


def extract_keywords_from_tass_browser_fallback() -> List[str]:
    """Извлекает ключевые слова с TASS через браузерный фоллбэк."""
    print("[STAGE 2] Сбор ключевых слов с TASS (через браузерный фоллбэк)...")
    
    keywords = []
    
    try:
        # Пробуем несколько URL-ов TASS через браузерные инструменты
        tass_urls = [
            "https://tass.ru/mezhdunarodnaya-panorama",
            "https://tass.ru/politika",
            "https://tass.ru/svet"
        ]
        
        for url in tass_urls:
            try:
                # Используем browser_navigate + browser_snapshot для сбора
                from browser_navigator import navigate_and_extract
                
                result = navigate_and_extract(url)
                
                if result.get("ok") and result.get("title"):
                    title = result["title"]
                    # Разбиваем заголовок на ключевые слова
                    words = re.split(r'[\s,;]+', title.lower())
                    for word in words:
                        clean = re.sub(r'[<>"]', '', word).strip()
                        if len(clean) > 3 and len(clean) < 100:
                            keywords.append(clean)
                    
                    print(f"    [OK] URL {url}: {title[:50]}...")
                
            except Exception as e:
                print(f"    [WARN] Ошибка для {url}: {e}")
                continue
        
        print(f"    [OK] Найдено {len(keywords)} заголовков")
        return list(set(keywords))
        
    except ImportError:
        print("    [WARN] browser_navigator не найден, пропускаем TASS")
        return []
    
    except Exception as e:
        print(f"    [ERROR] Ошибка при сборе TASS: {e}")
        import traceback
        traceback.print_exc()
        return []


def main():
    """Основная функция обновления словаря."""
    print("=" * 60)
    print("Обновление динамического словаря ключевых слов")
    print(f"Время запуска: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    
    # Извлекаем ключевые слова с NewsNow
    newsnow_keywords = extract_keywords_from_newsnow()
    print(f"[RESULT] NewsNow: {len(newsnow_keywords)} уникальных заголовков")
    
    # Пробуем TASS через браузерный фоллбэк
    tass_keywords = extract_keywords_from_tass_browser_fallback()
    print(f"[RESULT] TASS (browser fallback): {len(tass_keywords)} уникальных заголовков")
    
    # Объединяем и дедуплицируем
    all_keywords = list(set(newsnow_keywords + tass_keywords))
    print(f"\n[STAGE 3] Дедупликация...")
    print(f"  [RESULT] Всего уникальных ключевых слов: {len(all_keywords)}")
    
    # Сортируем по частоте появления
    keyword_counts = {}
    for kw in newsnow_keywords + tass_keywords:
        keyword_counts[kw] = keyword_counts.get(kw, 0) + 1
    
    sorted_keywords = sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
    top_keywords = [kw for kw, count in sorted_keywords[:100]]
    
    # Если tass_keywords пустой, используем только newsnow
    if not tass_keywords:
        print("[STAGE 3.5] TASS недоступен, используем только NewsNow")
        keyword_counts = {}
        for kw in newsnow_keywords:
            keyword_counts[kw] = keyword_counts.get(kw, 0) + 1
        sorted_keywords = sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
        top_keywords = [kw for kw, count in sorted_keywords[:100]]
    
    print(f"\n[STAGE 4] Топ-100 ключевых слов:")
    for i, kw in enumerate(top_keywords[:50], 1):  # Показываем топ-50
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
        "collection_method": "playwright_newsnow + browser_fallback_tass"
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
        new_keywords = [kw for kw in top_keywords if kw not in existing_set] or []
        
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
            "last_update_note": f"Обновлено из NewsNow и TASS (browser fallback). Новые слова: {len(new_keywords)}"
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
    print(f"TASS (browser fallback) заголовков: {len(tass_keywords)}")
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
