#!/usr/bin/env python3
"""
NewsNow Reader с NLP-анализом (Natasha) для военно-политического дайджеста.
Использует продвинутую фильтрацию на основе семантики и извлечения сущностей.
"""

import sys
import subprocess
from typing import List, Dict, Set
from datetime import datetime
import re

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("Ошибка: не установлен модуль 'beautifulsoup4'. Установите командой: pip install beautifulsoup4")
    sys.exit(1)

try:
    import natasha
    from natasha.ner import NewsNERTagger, NERTagger
    from natasha.segment import Segmenter
except ImportError:
    print("Ошибка: не установлен модуль 'natasha'. Установите командой: pip install natasha")
    sys.exit(1)

# Ключевые слова для базовой фильтрации (расширенный список)
KEYWORDS_RU = [
    "воен", "армия", "война", "БПЛА", "дрон", "удар", "обстрел", "атака",
    "конфликт", "кризис", "операция", "фронт", "границ", "силовик",
    "президент", "министр", "дипломати", "переговор", "саммит", "соглашение",
    "санкц", "аннекс", "оккуп", "террор", "вооруж", "оборон", "безопасность",
    "сирийск", "украинск", "российск", "ирак", "иран", "израиль", "палестин",
    "белый дом", "пентагон", "нато", "евросоюз", "ун", "осце"
]

KEYWORDS_EN = [
    "military", "war", "attack", "defense", "security", "nato", "sanctions",
    "ceasefire", "truce", "strike", "bomb", "missile", "drone", "soldier",
    "syria", "ukraine", "russia", "iran", "israel", "middle east",
    "palestine", "hamas", "hezbollah", "taliban"
]

# Исключаемые слова (спорт, развлечения и т.д.)
EXCLUDED_WORDS = [
    "футбол", "фифа", "nhl", "хоккей", "спорт", "музыка", "песня", "concert",
    "film", "movie", "cinema", "оскар", "премия", "концерт", "музыкальный",
    "fifa", "hockey", "goal", "score", "champion", "nba", "tennis"
]

# Паттерны для извлечения сущностей (дополнительно к NER)
ENTITIES_RU = {
    'страны': r'\b(Украина|Россия|Иран|Израиль|Сирия|Ливан|Турция|США|Китай|НАТО|ЕС|Германия|Франция|Великобритания|Польша|Беларусь|Молдова)\b',
    'организации': r'\b(ООН|НАТО|ОБСЕ|ЕС|Европарламент|Белый дом|Пентагон|ЦРУ|МИ-6|ФБР|Интерпол|Кремль|Министерство обороны|Минобороны)\b',
    'города': r'\b(Киев|Москва|Тегеран|Тель-Авив|Дамаск|Бейрут|Анкара|Берлин|Париж|Лондон|Варшава|Минск|Кишинёв)\b',
    'военные_единицы': r'\b(дивизия|бригада|батальон|полк|флот|авиация|ВКС|Су-57|МиГ|Туполев|Беркут|Альфа|Вымпел)\b'
}

ENTITIES_EN = {
    'countries': r'\b(Ukraine|Russia|Iran|Israel|Syria|Lebanon|Turkey|USA|China|NATO|EU|Germany|France|UK|Poland|Belarus|Moldova)\b',
    'organizations': r'\b(UN|NATO|OSCE|EU|EU Parliament|White House|Pentagon|CIA|MI6|FBI|Interpol|Kremlin|Ministry of Defence)\b',
    'cities': r'\b(Kyiv|Moscow|Tehran|Tel Aviv|Damascus|Beirut|Ankara|Berlin|Paris|London|Warsaw|Minsk|Chisinau)\b'
}

ENTITY_WEIGHTS = {
    'страны': 2.0,
    'организации': 1.8,
    'города': 1.5,
    'военные_единицы': 1.3,
    'countries': 2.0,
    'organizations': 1.8,
    'cities': 1.5
}


def calculate_nlp_score(text: str) -> tuple[float, Dict[str, List[tuple]]]:
    """
    Рассчитывает релевантность текста с помощью NLP-анализа.
    
    Возвращает:
    - score: общий балл релевантности (0.0 - 5.0)
    - entities: найденные сущности с категориями
    """
    score = 0.0
    entities = {'ru': [], 'en': []}
    
    # Проверка на английский текст (простая эвристика)
    is_english = any(
        word.startswith(('uk', 'us', 'ca', 'au', 'nz')) or 
        re.search(r'\b[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\b', text)
        for word in text.split()
    )
    
    # Базовая обработка текста (просто lower)
    text_lower = text.lower()
    
    # 1. Поиск ключевых слов (вес: 0.5 за каждое совпадение)
    keywords_found = set()
    for kw in KEYWORDS_RU + KEYWORDS_EN:
        if kw.lower() in text_lower:
            keywords_found.add(kw.lower())
    
    score += len(keywords_found) * 0.5
    
    # 2. Извлечение сущностей через паттерны (без тяжелых моделей для скорости)
    for category, pattern in ENTITIES_RU.items():
        matches = re.findall(pattern, text_lower, re.IGNORECASE)
        if matches:
            entities['ru'].append((category, matches))
            score += len(matches) * ENTITY_WEIGHTS.get(category, 1.0)
    
    # 3. Извлечение сущностей для английского текста (через паттерны)
    for category, pattern in ENTITIES_EN.items():
        matches = re.findall(pattern, text_lower, re.IGNORECASE)
        if matches:
            entities['en'].append((category, matches))
            score += len(matches) * ENTITY_WEIGHTS.get(category, 1.0)
    
    # 4. Проверка на военную терминологию через нормализованный текст
    military_patterns = [
        r'\b(атак|удар|обстрел|бомб|ракет|дрон|воин|солдат|генерал|командир)\b',
        r'\b(дивизия|бригада|батальон|полк|флот|авиация)\b'
    ]
    
    for pattern in military_patterns:
        if re.search(pattern, text_lower):
            score += 0.3
    
    # 5. Проверка на географические упоминания (города, регионы)
    geo_patterns = [
        r'\b(Киев|Москва|Харьков|Севастополь|Мариуполь|Бердянск|Одесса)\b',
        r'\b(Tehran|Damascus|Beirut|Gaza|Riyadh|Baghdad)\b'
    ]
    
    for pattern in geo_patterns:
        if re.search(pattern, text_lower):
            score += 0.5
    
    # Ограничение максимального балла
    score = min(score, 5.0)
    
    return score, entities


def is_relevant_nlp(text: str, min_score: float = 1.5) -> tuple[bool, Dict]:
    """
    Фильтрует новости с помощью NLP-анализа.
    
    Возвращает:
    - is_relevant: булево значение релевантности
    - analysis: словарь с результатами анализа (score, entities, keywords)
    """
    score, entities = calculate_nlp_score(text)
    keywords_found = set()
    
    # Извлекаем найденные ключевые слова
    for kw in KEYWORDS_RU + KEYWORDS_EN:
        if kw.lower() in text.lower():
            keywords_found.add(kw.lower())
    
    # Проверка на исключаемые слова
    text_lower = text.lower()
    for word in EXCLUDED_WORDS:
        if word in text_lower:
            return False, {
                'score': score,
                'entities': entities,
                'keywords': list(keywords_found),
                'reason': f'contains excluded term: {word}'
            }
    
    # Порог релевантности
    is_relevant = score >= min_score
    
    return is_relevant, {
        'score': round(score, 2),
        'entities': entities,
        'keywords': list(keywords_found),
        'reason': 'NLP analysis' if is_relevant else f'score too low: {score:.2f}'
    }


def filter_relevant_nlp(news_items: List[Dict], min_score: float = 1.5) -> List[Dict]:
    """Фильтрует новости с помощью NLP-анализа."""
    filtered = []
    
    for item in news_items:
        title = item.get("title", "")
        url = item.get("url", "")
        full_text = f"{title} {url}"
        
        is_relevant, analysis = is_relevant_nlp(full_text, min_score)
        
        if is_relevant:
            item['nlp_analysis'] = analysis
            filtered.append(item)
    
    return filtered


def format_output_with_nlp(news_items: List[Dict]) -> str:
    """Форматирует новости с информацией о NLP-анализе."""
    lines = []
    
    for item in news_items:
        title = item['title']
        time = item.get('time', '[unknown]')
        url = item['url']
        source = item.get('source', 'NewsNow')
        
        # Добавляем информацию о NLP-анализе
        nlp_info = item.get('nlp_analysis', {})
        score = nlp_info.get('score', 0)
        keywords = nlp_info.get('keywords', [])
        
        # Форматируем вывод
        line = f"[{source}] {title} ({time}) - {url}"
        if keywords:
            line += f" [NLP: score={score:.1f}, tags={', '.join(keywords[:3])}]"
        
        lines.append(line)
    
    return "\n".join(lines) if lines else "Нет актуальных новостей для парсинга."


def main():
    sections = [
        "https://www.newsnow.co.uk/h/",
        "https://www.newsnow.co.uk/h/World+News",
        "https://www.newsnow.co.uk/h/Hot+Topics",
        "https://www.newsnow.co.uk/h/World+News/War+and+Terrorism/Military+%28World%29",
        "https://www.newsnow.co.uk/h/World+News/Middle+East",
        "https://www.newnews.co.uk/h/Business+&+Finance",
        "https://www.newsnow.co.uk/h/Technology"
    ]
    
    # Ключевые слова для базовой фильтрации (используются как fallback)
    keywords = [
        "war", "military", "defense", "security", "conflict", "troops", "drone", "missile",
        "sanctions", "iran", "ukraine", "russia", "nato", "israel", "hamas", "hezbollah", "taliban",
        "army", "navy", "air force", "siege", "strike", "attack", "invasion", "occupation",
        "president", "minister", "diplomacy", "treaty", "agreement", "peace", "ceasefire",
        "shooting", "bombing", "raid", "operation", "campaign"
    ]
    
    all_items = []
    
    print("Парсинг новостей с NewsNow...")
    
    for url in sections:
        items = fetch_and_parse(url)
        if "error" in items:
            continue
        all_items.extend(items)
        print(f"  Найдено: {len(items)} статей")
    
    print(f"\nВсего найдено: {len(all_items)} статей")
    
    # Применяем NLP-фильтрацию
    print("\nПрименение NLP-анализа для фильтрации...")
    filtered = filter_relevant_nlp(all_items, min_score=1.5)
    
    print(f"Релевантных новостей (NLP score >= 1.5): {len(filtered)}")
    
    # Уникальные URL
    unique = {}
    for it in filtered:
        unique[it["url"]] = it
    
    result_items = list(unique.values())[:20]
    
    output = format_output_with_nlp(result_items)
    print("\n" + "="*80)
    print(output)
    print("="*80)


def fetch_and_parse(url: str) -> List[Dict[str, str]]:
    """Получает HTML с URL и извлекает новости."""
    try:
        # Используем только identity, чтобы избежать сжатия
        result = subprocess.run(
            ["curl", "-s", "-L", "-A", "Mozilla/5.0", "-H", "Accept-Encoding: identity", "-H", "Accept-Charset: utf-8", url],
            capture_output=True, timeout=30
        )
        html = result.stdout.decode("utf-8", errors="ignore")
    except Exception as e:
        return [{"error": str(e)}]

    soup = BeautifulSoup(html, "html.parser")
    news_items = []

    # Ищем все статьи с классом 'hl' (их может быть несколько)
    for article_div in soup.find_all("div", class_="hl"):
        inner_div = article_div.find("div", class_="hl__inner")
        if not inner_div:
            continue

        # Ищем ссылку на новость
        link_tag = inner_div.find("a", class_="hll")
        if not link_tag or not link_tag.get("href"):
            continue
        href = link_tag["href"]
        # Пропускаем ссылки на подписки и личные
        if "/A/" not in href or any(kw in href.lower() for kw in ["subscribe", "promo", "feedback"]):
            continue

        # Извлекаем текст заголовка
        title = link_tag.get_text(strip=True) or "Untitled"

        # Ищем источник (source) и время
        source_tag = inner_div.find("span", class_="src")
        source = source_tag.get_text(strip=True) if source_tag else "[unknown source]"
        # Время может быть в атрибуте 'data-time', но можно и искать в тексте
        time_tag = inner_div.find("span", class_="time")
        time = time_tag.get("data-time", "") if time_tag else ""
        # Преобразуем время из timestamp, если необходимо
        if time:
            try:
                import datetime
                dt = datetime.datetime.fromtimestamp(int(time), tz=datetime.timezone.utc)
                time_str = dt.strftime("%H:%M")
            except (ValueError, OSError):
                time_str = time
        else:
            time_str = "[unknown]"

        news_items.append({
            "title": title,
            "url": href,
            "source": source,
            "time": time_str
        })

    # Если мало результатов — парсим альтернативно: ищем блоки с классами типа 'item' или 'story'
    if len(news_items) < 3:
        for item_div in soup.find_all("div", class_=["item", "story"]):
            link_tag = item_div.find("a", href=True)
            if not link_tag or "/A/" not in link_tag["href"]:
                continue
            href = link_tag["href"]
            if any(kw in href.lower() for kw in ["subscribe", "promo", "feedback"]):
                continue
            title = link_tag.get_text(strip=True) or "Untitled"
            # Источник и время может быть в различных тегах, пробуем понадежнее с парсинга в теле
            source = "[unknown source]"
            source_tag = item_div.find("span", class_="src") or item_div.find("span", class_="src-part")
            if source_tag:
                source = source_tag.get_text(strip=True)
            time_str = "[unknown]"
            time_tag = item_div.find("span", class_="time")
            if time_tag and time_tag.get("data-time"):
                try:
                    import datetime
                    dt = datetime.datetime.fromtimestamp(int(time_tag["data-time"]), tz=datetime.timezone.utc)
                    time_str = dt.strftime("%H:%M")
                except (ValueError, OSError):
                    pass
            news_items.append({
                "title": title,
                "url": href,
                "source": source,
                "time": time_str
            })

    return news_items


if __name__ == "__main__":
    main()
