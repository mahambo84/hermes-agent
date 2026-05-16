"""Тесты парсера /topic_brief."""

from __future__ import annotations

import sys
from pathlib import Path

DIGEST_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))

from topic_brief_command_parser import parse_topic_brief_command  # noqa: E402


def test_parse_basic_topic() -> None:
    p = parse_topic_brief_command("/topic_brief реакция международного сообщества")
    assert p.topic == "реакция международного сообщества"
    assert p.depth == "full"
    assert p.time_window == "72h"


def test_parse_bot_suffix() -> None:
    p = parse_topic_brief_command("/topic_brief@hermes_bot тема")
    assert p.topic == "тема"


def test_parse_flags() -> None:
    p = parse_topic_brief_command(
        "/topic_brief --window 48h --depth normal --focus middle_east событие в регионе"
    )
    assert p.time_window == "48h"
    assert p.depth == "normal"
    assert p.geographic_focus == "middle_east"
    assert "событие" in p.topic
