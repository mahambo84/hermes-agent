#!/usr/bin/env python3
"""
Извлечение тем и простых сущностей из текста поста.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HASHTAG_RE = re.compile(r"#([A-Za-zА-Яа-я0-9_]{2,})")
WORD_RE = re.compile(r"[A-Za-zА-Яа-я][A-Za-zА-Яа-я0-9_-]{2,}")


@dataclass(frozen=True)
class TopicFeatures:
    topic_cluster: str
    entities: list[str]
    hashtags: list[str]


TOPIC_KEYWORDS: dict[str, list[str]] = {
    "транспорт": ["поезд", "электричк", "метро", "мцд", "вокзал", "рельс", "турникет"],
    "авто": ["авто", "машин", "двигател", "бензин", "дизель", "диагностик", "шины"],
    "технологии": ["ии", "ai", "нейросет", "код", "разработк", "api", "сервер"],
    "политика": ["закон", "правитель", "министр", "дума", "выборы", "президент"],
    "финансы": ["рубл", "доллар", "курс", "инфляц", "бюджет", "банк", "рынок"],
    "безопасность": ["взлом", "кибер", "атака", "уязвим", "шифр", "darpa", "оборона"],
}


def _normalize_text(text: str) -> str:
    return " ".join((text or "").strip().split()).lower()


def detect_topic_cluster(text: str) -> str:
    normalized = _normalize_text(text)
    if not normalized:
        return "прочее"

    best_topic = "прочее"
    best_score = 0
    for topic, keywords in TOPIC_KEYWORDS.items():
        score = sum(1 for word in keywords if word in normalized)
        if score > best_score:
            best_topic = topic
            best_score = score
    return best_topic


def extract_entities(text: str, limit: int = 6) -> list[str]:
    words = WORD_RE.findall(text or "")
    entities = [token for token in words if token[:1].isupper()]
    # * Убираем дубликаты с сохранением порядка.
    unique: list[str] = []
    seen = set()
    for item in entities:
        lowered = item.lower()
        if lowered not in seen:
            seen.add(lowered)
            unique.append(item)
    return unique[:limit]


def extract_topic_features(text: str) -> TopicFeatures:
    hashtags = [tag.lower() for tag in HASHTAG_RE.findall(text or "")]
    return TopicFeatures(
        topic_cluster=detect_topic_cluster(text),
        entities=extract_entities(text),
        hashtags=hashtags[:6],
    )
