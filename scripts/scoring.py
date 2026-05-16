#!/usr/bin/env python3
"""
Скоринг v3 для оценки интереса постов.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any

from config import ScoringWeights
from topic_features import TopicFeatures, extract_topic_features

LINK_RE = re.compile(r"https?://", re.IGNORECASE)
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")


@dataclass(frozen=True)
class PostScore:
    total: float
    freshness: float
    media: float
    activity: float
    mentions: float
    views: float
    penalties: float
    reactions: int | None
    comments: int | None
    forwards: int | None
    entities: list[str]
    topic_cluster: str
    trend_delta: int | None


def _text_from_message(msg: Any) -> str:
    text = getattr(msg, "text", None) or getattr(msg, "caption", None) or ""
    return str(text).strip()


def _word_count(text: str) -> int:
    return len([w for w in text.split() if w])


def _freshness_score(age_hours: float, w: ScoringWeights) -> float:
    if age_hours < 1:
        return 1.0 * w.freshness
    if age_hours < 4:
        return 0.7 * w.freshness
    if age_hours < 24:
        return 0.4 * w.freshness
    if age_hours < 72:
        return 0.2 * w.freshness
    return 0.0


def _activity_score(text: str, w: ScoringWeights, is_supergroup: bool) -> float:
    words = _word_count(text)
    if words == 0:
        return 0.0

    # * Для супергрупп допускаем более короткие «реактивные» сообщения.
    if words <= 2:
        return (0.5 if is_supergroup else 0.2) * w.activity
    if words <= 12:
        return 1.0 * w.activity
    if words <= 40:
        return 0.7 * w.activity
    return 0.4 * w.activity


def _noise_penalty(text: str, w: ScoringWeights) -> float:
    if not text:
        return 0.0
    words = _word_count(text)
    links = len(LINK_RE.findall(text))
    emoji_count = len(EMOJI_RE.findall(text))

    penalty = 0.0
    if words <= 1:
        penalty += w.noise_penalty
    if links > 2 and words < 8:
        penalty += w.links_penalty
    if emoji_count > 6 and words < 5:
        penalty += 0.3
    return penalty


def score_message(
    msg: Any,
    now: datetime,
    weights: ScoringWeights,
    include_views: bool,
    is_supergroup: bool,
    with_entities: bool,
    trend_delta: int | None = None,
) -> PostScore:
    msg_date = getattr(msg, "date", None)
    age_hours = (now - msg_date).total_seconds() / 3600 if msg_date else 9999

    text = _text_from_message(msg)
    has_media = bool(getattr(msg, "media", None))
    mentions = getattr(msg, "mentions", []) or []
    views = int(getattr(msg, "views", 0) or 0)
    is_forwarded = bool(getattr(msg, "forward_date", None))
    forwards_count = getattr(msg, "forwards", None)
    comments_count = getattr(msg, "replies", None)
    comments_count = getattr(comments_count, "replies", None) if comments_count is not None else None
    reactions = getattr(msg, "reactions", None)
    reactions_count = getattr(reactions, "count", None) if reactions is not None else None

    topic_features = extract_topic_features(text) if with_entities else TopicFeatures("прочее", [], [])

    freshness = _freshness_score(age_hours, weights)
    media = weights.media if has_media else 0.0
    activity = _activity_score(text, weights, is_supergroup=is_supergroup)
    mention_score = min(2.0, len(mentions) * 0.5) * weights.mentions
    views_score = (min(1.0, views / 2000) * weights.views) if include_views else 0.0
    forwarded_bonus = weights.forwarded_bonus if is_forwarded else 0.0
    penalties = _noise_penalty(text, weights)

    total = max(0.0, freshness + media + activity + mention_score + views_score + forwarded_bonus - penalties)
    return PostScore(
        total=round(total, 3),
        freshness=round(freshness, 3),
        media=round(media, 3),
        activity=round(activity, 3),
        mentions=round(mention_score, 3),
        views=round(views_score, 3),
        penalties=round(penalties, 3),
        reactions=int(reactions_count) if reactions_count is not None else None,
        comments=int(comments_count) if comments_count is not None else None,
        forwards=int(forwards_count) if forwards_count is not None else None,
        entities=topic_features.entities,
        topic_cluster=topic_features.topic_cluster,
        trend_delta=trend_delta,
    )
