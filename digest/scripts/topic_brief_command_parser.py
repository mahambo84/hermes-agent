#!/usr/bin/env python3
"""Парсер команд /topic_brief для Hermes gateway и CLI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Depth = Literal["light", "normal", "full"]
Focus = Literal["global", "africa", "middle_east", "eastern_europe"]


@dataclass
class TopicBriefCommand:
    topic: str
    time_window: str = "72h"
    depth: Depth = "full"
    geographic_focus: Focus = "global"
    raw_command: str = ""


_TIME_WINDOW_RE = re.compile(r"--window\s+(\d+[hd])", re.IGNORECASE)
_DEPTH_RE = re.compile(r"--depth\s+(light|normal|full)", re.IGNORECASE)
_FOCUS_RE = re.compile(
    r"--focus\s+(global|africa|middle_east|eastern_europe)",
    re.IGNORECASE,
)


def _strip_bot_suffix(text: str) -> str:
    text = text.strip()
    if text.lower().startswith("/topic_brief"):
        rest = text[len("/topic_brief") :].lstrip()
        if rest.startswith("@"):
            parts = rest.split(maxsplit=1)
            rest = parts[1] if len(parts) > 1 else ""
        return rest.strip()
    return text


def parse_topic_brief_command(text: str) -> TopicBriefCommand:
    """Разбирает `/topic_brief ...` или произвольную строку с флагами."""
    raw = (text or "").strip()
    body = _strip_bot_suffix(raw) if raw.lower().startswith("/topic_brief") else raw

    time_window = "72h"
    depth: Depth = "full"
    geographic_focus: Focus = "global"

    m = _TIME_WINDOW_RE.search(body)
    if m:
        time_window = m.group(1).lower()
        body = _TIME_WINDOW_RE.sub("", body).strip()
    m = _DEPTH_RE.search(body)
    if m:
        depth = m.group(1).lower()  # type: ignore[assignment]
        body = _DEPTH_RE.sub("", body).strip()
    m = _FOCUS_RE.search(body)
    if m:
        geographic_focus = m.group(1).lower()  # type: ignore[assignment]
        body = _FOCUS_RE.sub("", body).strip()

    topic = re.sub(r"\s+", " ", body).strip()
    if not topic and raw:
        topic = raw

    return TopicBriefCommand(
        topic=topic,
        time_window=time_window,
        depth=depth,
        geographic_focus=geographic_focus,
        raw_command=raw,
    )
