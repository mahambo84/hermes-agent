#!/usr/bin/env python3
"""
Скрипт для сбора открытых источников по военно-политической обстановке.

Используется в рамках диссертационного исследования для:
- Сбор новостей и аналитики из открытых СМИ
- Извлечение данных о событиях, позициях сторон, оценках ситуации
- Форматирование для последующего ML-анализа

Ограничения:
- Только открытые источники (open sources only)
- Ограниченный набор источников (limited datasets)
- Фокус на информационной обстановке
"""

import json
import re
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict


@dataclass
class Event:
    """Событие/новость из открытых источников"""
    source: str
    title: str
    date: str
    category: str  # military, political, economic, diplomatic, etc.
    summary: str
    full_text: Optional[str] = None
    entities: List[Dict] = None  # {"name": "...", "role": "..."}
    sentiment: Optional[str] = None  # positive, negative, neutral
    confidence_score: Optional[float] = None


def extract_date(text: str) -> str:
    """Извлечь дату из текста"""
    patterns = [
        r'(\d{1,2}\.\d{1,2}\.\d{2,4})',  # DD.MM.YY/YY or D.M.YYYY
        r'(\d{4}-\d{2}-\d{2})',  # YYYY-MM-DD
        r'(\d{1,2} [яюфвмasonдпр][аыуоеи]?\s+\d{1,2},?\s+\d{4})',  # Russian date format
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return datetime.now().strftime("%Y-%m-%d")


def extract_entities(text: str) -> List[Dict]:
    """Извлечь сущности (страны, организации, личности)"""
    # Упрощённый парсер — для реального использования нужен NER-модель
    entities = []
    
    # Паттерны для стран
    countries = [
        'Россия', 'США', 'Китай', 'Украина', 'Казахстан', 'Беларусь',
        'Турция', 'Иран', 'Сирия', 'Ирак', 'Афганистан', 'Польша',
        'Германия', 'Франция', 'Великобритания', 'НATO', 'ОДКБ'
    ]
    
    for country in countries:
        if country in text:
            entities.append({"name": country, "type": "country", "role": None})
    
    return entities


def normalize_text(text: str) -> str:
    """Нормализация текста для последующего анализа"""
    # Удалить лишние пробелы
    text = re.sub(r'\s+', ' ', text)
    # Привести к нижнему регистру
    text = text.lower()
    return text


def collect_sources(urls: List[str]) -> Dict[str, Event]:
    """
    Сбор событий из указанных URL.
    
    Args:
        urls: Список URL источников (новости, аналитика)
    
    Returns:
        Словарь событий по источникам
    """
    events = {}
    
    for url in urls:
        try:
            # TODO: Реализовать парсинг конкретного источника
            # Для демонстрации — заглушка
            print(f"Processing URL: {url}")
            
            # В реальном использовании здесь будет:
            # - HTTP запрос к источнику
            # - Парсинг HTML/JSON
            # - Извлечение контента
            
            event = Event(
                source=url,
                title="Event from source",
                date=datetime.now().strftime("%Y-%m-%d"),
                category="general",
                summary="Summary of the event",
                full_text=None,
                entities=[],
                sentiment=None,
                confidence_score=0.5  # Placeholder
            )
            
            events[url] = event
            
        except Exception as e:
            print(f"Error processing {url}: {e}")
    
    return events


def save_events(events: Dict[str, Event], output_path: str):
    """Сохранение событий в JSON"""
    data = {key: asdict(value) for key, value in events.items()}
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print(f"Saved {len(events)} events to {output_path}")


def load_events(input_path: str) -> Dict[str, Event]:
    """Загрузка событий из JSON"""
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    events = {}
    for key, value in data.items():
        events[key] = Event(**value)
    
    return events


def filter_by_category(events: Dict[str, Event], categories: List[str]) -> Dict[str, Event]:
    """Фильтрация событий по категориям"""
    filtered = {k: v for k, v in events.items() if v.category in categories}
    return filtered


def aggregate_by_date(events: Dict[str, Event], date_format: str = "%Y-%m-%d") -> Dict[str, List[Event]]:
    """Агрегация событий по датам"""
    aggregated = {}
    
    for event in events.values():
        date = event.date[:10] if len(event.date) >= 10 else event.date
        if date not in aggregated:
            aggregated[date] = []
        aggregated[date].append(event)
    
    return aggregated


def main():
    """Основная функция"""
    # Пример использования
    
    # 1. Определение источников (open sources only!)
    sources = [
        "https://tass.ru",
        "https://ria.ru",
        "https://rbc.ru",
        # Добавить другие открытые источники
    ]
    
    # 2. Сбор событий
    events = collect_sources(sources)
    
    # 3. Сохранение
    output_path = "/tmp/events_$(date +%Y-%m-%d).json"
    save_events(events, output_path)
    
    # 4. Агрегация по датам
    aggregated = aggregate_by_date(events)
    print(f"\nAggregated events by date:")
    for date, event_list in sorted(aggregated.items()):
        print(f"{date}: {len(event_list)} events")


if __name__ == "__main__":
    main()
