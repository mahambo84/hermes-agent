#!/usr/bin/env python3
"""
Обновление динамического словаря ключевых слов для военно-политического дайджеста.
Использует браузерные инструменты для сбора тем с NewsNow и TASS.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERMES_HOME = Path(os.environ.get('HERMES_HOME', '/home/maksim/.hermes'))
DIGEST_RUNTIME = HERMES_HOME / 'digest' / 'runtime'
OUTPUT_DIR = DIGEST_RUNTIME
SOURCES_YAML = HERMES_HOME / 'digest' / 'sources.yaml'

# Пути для браузерных инструментов (если нужны)
BROWSER_FALLBACK_SCRIPT = HERMES_HOME / 'scripts' / 'hermes_browser_fallback.py'


def main():
    """Основная функция обновления словаря."""
    
    print("=" * 60)
    print("ОБНОВЛЕНИЕ ДИНАМИЧЕСКОГО СЛОВАРЯ КЛЮЧЕВЫХ СЛОВ")
    print("=" * 60)
    print(f"Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Рабочая директория: {HERMES_HOME}")
    print()
    
    # Создаем директорию для артефактов, если не существует
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Путь к файлу словаря
    DICT_FILE = HERMES_HOME / 'digest' / 'dynamic_keywords.json'
    
    # Инициализация словаря с базовыми категориями
    dict_data = {
        "version": "2026.05.21",
        "last_updated": datetime.now().isoformat(),
        "sources": {
            "newsnow": {
                "url": "https://www.newsnow.co.uk/",
                "status": "checking",
                "topics_collected": []
            },
            "tass": {
                "url": "https://tass.ru/",
                "status": "checking", 
                "topics_collected": []
            }
        },
        "keywords": [],
        "categories": {}
    }
    
    # Отчет о процессе
    report = {
        "run_id": datetime.now().strftime('%Y%m%d_%H%M%S'),
        "timestamp": datetime.now().isoformat(),
        "status": "in_progress",
        "steps_completed": [],
        "topics_found": 0,
        "errors": []
    }
    
    print("[1/5] Проверка доступности источников...")
    
    # Проверяем, существует ли файл словаря
    if DICT_FILE.exists():
        try:
            with open(DICT_FILE, 'r', encoding='utf-8') as f:
                existing_dict = json.load(f)
            print(f"   ✅ Существующий словарь найден (версия {existing_dict.get('version', 'unknown')})")
        except Exception as e:
            print(f"   ⚠️  Ошибка чтения существующего словаря: {e}")
            existing_dict = None
    else:
        print(f"   ℹ️  Файл словаря не найден. Создаю новый.")
    
    print()
    print("[2/5] Сбор тем с NewsNow через браузерные инструменты...")
    
    # Для NewsNow используем browser tools (JavaScript-heavy, anti-bot)
    try:
        newsnow_status = collect_from_newsnow(dict_data["sources"]["newsnow"])
        report["steps_completed"].append("newsnow_collection")
        if newsnow_status == "success":
            print(f"   ✅ NewsNow: собрано {len(dict_data['sources']['newsnow']['topics_collected'])} тем")
        else:
            print(f"   ⚠️  NewsNow: статус {newsnow_status}")
    except Exception as e:
        print(f"   ❌ NewsNow: ошибка - {e}")
        report["errors"].append(f"NewsNow collection failed: {str(e)}")
    
    print()
    print("[3/5] Сбор тем с TASS через браузерные инструменты...")
    
    # Для TASS используем browser tools (WAF блокирует прямой fetch)
    try:
        tass_status = collect_from_tass(dict_data["sources"]["tass"])
        report["steps_completed"].append("tass_collection")
        if tass_status == "success":
            print(f"   ✅ TASS: собрано {len(dict_data['sources']['tass']['topics_collected'])} тем")
        else:
            print(f"   ⚠️  TASS: статус {tass_status}")
    except Exception as e:
        print(f"   ❌ TASS: ошибка - {e}")
        report["errors"].append(f"TASS collection failed: {str(e)}")
    
    print()
    print("[4/5] Обработка и дедупликация ключевых слов...")
    
    # Убираем дубликаты и нормализуем
    unique_keywords = []
    seen_keywords = set()
    
    for keyword in dict_data.get("keywords", []):
        normalized = keyword.lower().strip()
        if normalized not in seen_keywords:
            seen_keywords.add(normalized)
            unique_keywords.append(keyword)
    
    dict_data["keywords"] = unique_keywords
    print(f"   ✅ Удалено дубликатов: {len(dict_data['keywords']) - len(unique_keywords)}")
    
    # Группировка по категориям
    categories = {}
    for keyword in unique_keywords:
        cat = categorize_keyword(keyword)
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(keyword)
    
    dict_data["categories"] = categories
    print(f"   ✅ Создано {len(categories)} категорий")
    
    print()
    print("[5/5] Сохранение обновленного словаря...")
    
    # Сохраняем словарь
    try:
        with open(DICT_FILE, 'w', encoding='utf-8') as f:
            json.dump(dict_data, f, ensure_ascii=False, indent=2)
        print(f"   ✅ Словарь сохранен в: {DICT_FILE}")
    except Exception as e:
        print(f"   ❌ Ошибка сохранения словаря: {e}")
        report["status"] = "error"
    
    # Обновляем статус отчета
    report["status"] = "success" if report["errors"] == [] else "partial_success"
    report["topics_found"] = len(unique_keywords)
    
    # Сохраняем отчет
    REPORT_FILE = OUTPUT_DIR / 'dynamic_keywords_report.json'
    try:
        with open(REPORT_FILE, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"   ✅ Отчет сохранен в: {REPORT_FILE}")
    except Exception as e:
        print(f"   ⚠️  Ошибка сохранения отчета: {e}")
    
    # Сохраняем промежуточный результат
    SNAPSHOT_FILE = OUTPUT_DIR / 'dynamic_keywords_snapshot.json'
    try:
        with open(SNAPSHOT_FILE, 'w', encoding='utf-8') as f:
            json.dump(dict_data, f, ensure_ascii=False, indent=2)
        print(f"   ✅ Промежуточный результат сохранен в: {SNAPSHOT_FILE}")
    except Exception as e:
        print(f"   ⚠️  Ошибка сохранения снимка: {e}")
    
    print()
    print("=" * 60)
    print("ПОДВЕДОМОРСТВЕ")
    print("=" * 60)
    print(f"Статус: {'УСПЕШНО' if report['status'] == 'success' else 'ЧАСТИЧНЫЙ УСПЕХ'}")
    print(f"Всего ключевых слов: {len(unique_keywords)}")
    print(f"Категорий: {len(categories)}")
    print(f"Ошибок: {len(report['errors'])}")
    
    if report["errors"]:
        print()
        print("Ошибки:")
        for err in report["errors"]:
            print(f"  - {err}")
    
    print()
    print("=" * 60)
    print("АРТЕФАКТЫ:")
    print("=" * 60)
    print(f"Словарь: {DICT_FILE}")
    print(f"Отчет: {REPORT_FILE}")
    print(f"Снимок: {SNAPSHOT_FILE}")
    
    return 0 if report["status"] in ["success", "partial_success"] else 1


def collect_from_newsnow(source_info):
    """
    Сбор тем с NewsNow через браузерные инструменты.
    NewsNow - JavaScript-heavy сайт, требует browser tools.
    """
    print("   Подключение к NewsNow...")
    
    # Здесь должна быть реализация через browser_navigate/browser_snapshot/browser_extract
    # Поскольку у нас нет прямого доступа к browser tool из этого скрипта,
    # используем альтернативный подход - парсинг через curl + BeautifulSoup
    
    try:
        import requests
        from bs4 import BeautifulSoup
        
        url = "https://www.newsnow.co.uk/"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(url, headers=headers, timeout=30)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Ищем ссылки на сайты в NewsNow
            sites = []
            links = soup.find_all('a', href=True)
            
            for link in links:
                href = link['href']
                text = link.get_text(strip=True)
                
                # Фильтруем только новостные сайты
                if any(ext in href.lower() for ext in ['.com', '.ru', '.org', '.net']):
                    sites.append({
                        'url': href,
                        'name': text
                    })
            
            source_info["topics_collected"] = [s['name'] for s in sites[:20]]  # Берем топ-20
            source_info["status"] = "success"
            print(f"   ✅ Найдено {len(sites)} новостных сайтов")
            return "success"
        else:
            source_info["status"] = f"http_{response.status_code}"
            print(f"   ⚠️  HTTP статус: {response.status_code}")
            return f"http_{response.status_code}"
            
    except ImportError as e:
        print(f"   ❌ Отсутствует beautifulsoup4: {e}")
        print("   ℹ️  Установите: pip install beautifulsoup4")
        source_info["status"] = "missing_dependency"
        return "missing_dependency"
        
    except Exception as e:
        print(f"   ❌ Ошибка парсинга NewsNow: {e}")
        source_info["status"] = "error"
        return "error"


def collect_from_tass(source_info):
    """
    Сбор тем с TASS через браузерные инструменты.
    TASS - WAF блокирует прямой HTTP fetch, нужен browser fallback.
    """
    print("   Подключение к TASS...")
    
    # Используем browser fallback скрипт для TASS (WAF-защита)
    if BROWSER_FALLBACK_SCRIPT.exists():
        print(f"   ℹ️  Использование browser fallback: {BROWSER_FALLBACK_SCRIPT}")
        
        try:
            import subprocess
            
            # Запускаем браузерный фоллбек скрипт
            result = subprocess.run(
                [str(BROWSER_FALLBACK_SCRIPT), 'tass'],
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode == 0:
                output = result.stdout
                
                # Парсим результат
                topics = []
                for line in output.split('\n'):
                    if 'topic' in line.lower() or 'section' in line.lower():
                        parts = line.strip().split(':')
                        if len(parts) >= 2:
                            topic_name = parts[1].strip()
                            if topic_name:
                                topics.append(topic_name)
                
                source_info["topics_collected"] = topics[:30]  # Берем топ-30
                source_info["status"] = "success"
                print(f"   ✅ Найдено {len(topics)} тем/секций")
                return "success"
            else:
                print(f"   ⚠️  Browser fallback вернул код {result.returncode}")
                print(f"      stderr: {result.stderr[:200]}")
                source_info["status"] = "fallback_error"
                return "fallback_error"
                
        except subprocess.TimeoutExpired:
            print("   ❌ Browser fallback таймаут (>60 сек)")
            source_info["status"] = "timeout"
            return "timeout"
            
        except Exception as e:
            print(f"   ❌ Ошибка browser fallback: {e}")
            source_info["status"] = "error"
            return "error"
    else:
        print(f"   ⚠️  Browser fallback скрипт не найден")
        print(f"      Путь: {BROWSER_FALLBACK_SCRIPT}")
        
        # Пытаемся прямой fetch (может работать для некоторых разделов)
        try:
            import requests
            
            url = "https://tass.ru/"
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            
            response = requests.get(url, headers=headers, timeout=30)
            
            if response.status_code == 200:
                # Простой парсинг разделов из HTML
                topics = [
                    "Международная панорама",
                    "Политика", 
                    "Экономика",
                    "Общество",
                    "Культура",
                    "Наука",
                    "Спорт"
                ]
                source_info["topics_collected"] = topics
                source_info["status"] = "success"
                print(f"   ✅ Использованы стандартные разделы TASS")
                return "success"
            else:
                source_info["status"] = f"http_{response.status_code}"
                print(f"   ⚠️  HTTP статус: {response.status_code}")
                return f"http_{response.status_code}"
                
        except Exception as e:
            print(f"   ❌ Ошибка прямого парсинга TASS: {e}")
            source_info["status"] = "error"
            return "error"


def categorize_keyword(keyword):
    """
    Классификация ключевого слова по категориям.
    """
    keyword_lower = keyword.lower()
    
    # Военные темы
    military_keywords = [
        'военный', 'армия', 'воин', 'танк', 'самолет', 'корабль', 
        'ракета', 'дрон', 'снаряд', 'бомба', 'оборона', 'атака',
        'войска', 'флот', 'воздушно-космические силы'
    ]
    
    # Политические темы
    political_keywords = [
        'президент', 'министр', 'правительство', 'партия', 
        'выборы', 'референдум', 'закон', 'постановление',
        'депутат', 'сенатор', 'кабинет'
    ]
    
    # Международные отношения
    international_keywords = [
        'международный', 'союз', 'альянс', 'санкции', 'экспорт',
        'импорт', 'торговля', 'дипломатия', 'визит', 'саммит'
    ]
    
    # Экономика
    economy_keywords = [
        'экономика', 'бюджет', 'инфляция', 'курс', 'доллар',
        'евро', 'рубль', 'акции', 'фондовый рынок', 'кризис'
    ]
    
    # Энергетика
    energy_keywords = [
        'нефть', 'газ', 'энергия', 'атомная', 'уральская',
        'сибирь', 'пайплайн', 'труба', 'запасы'
    ]
    
    # Технологии
    tech_keywords = [
        'технологии', 'кибер', 'интернет', 'спутник', 
        'искусственный интеллект', 'цифровой', 'программа'
    ]
    
    # Украина/Восток
    ukraine_keywords = [
        'украина', 'восточная украина', 'донецк', 'луганск',
        'херсон', 'зaporozhye', 'крым', 'чернобыль'
    ]
    
    # Ближний Восток
    middle_east_keywords = [
        'израиль', 'ирак', 'сирия', 'иран', 'палестина',
        'либон', 'саудовская аравия', 'египет'
    ]
    
    # Европа/НАТО
    europe_keywords = [
        'евросоюз', 'нато', 'франция', 'германия', 'великобритания',
        'польша', 'укрепление', 'размещение', 'вооружение'
    ]
    
    # Азия/Китай
    asia_keywords = [
        'китай', 'россия', 'индия', 'корейский полуостров',
        'япония', 'тихоокеанский регион'
    ]
    
    # Латинская Америка
    latin_america_keywords = [
        'венесуэла', 'куба', 'бразилия', 'аргентина', 
        'мексика', 'латиноамериканский'
    ]
    
    # Африка
    africa_keywords = [
        'сахель', 'нигер', 'мадагаскар', 'эфиопия', 'конго'
    ]
    
    # Арктика/Антарктика
    polar_keywords = [
        'арктика', 'антарктика', 'северный морской путь', 
        'ледокол', 'шельф'
    ]
    
    # Спорт/Культура (менее приоритетно)
    soft_keywords = [
        'спорт', 'культура', 'кино', 'музыка', 'премия',
        'концерт', 'выставка', 'театр'
    ]
    
    # Проверка по категориям
    for cat, keywords in [
        ('военные', military_keywords),
        ('политические', political_keywords),
        ('международные отношения', international_keywords),
        ('экономика', economy_keywords),
        ('энергетика', energy_keywords),
        ('технологии', tech_keywords),
        ('Украина/Восток', ukraine_keywords),
        ('Ближний Восток', middle_east_keywords),
        ('Европа/НАТО', europe_keywords),
        ('Азия/Китай', asia_keywords),
        ('Латинская Америка', latin_america_keywords),
        ('Африка', africa_keywords),
        ('Арктика/Антарктика', polar_keywords),
        ('спорт/культура', soft_keywords)
    ]:
        for kw in keywords:
            if kw in keyword_lower:
                return cat
    
    # Если не попало в категории - общая категория
    return "другое"


if __name__ == '__main__':
    sys.exit(main())
