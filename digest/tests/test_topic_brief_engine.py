"""
test_topic_brief_engine.py — pytest-проверки engine pipeline и topic_brief
runner (K5).

* DigestProfile.from_yaml читает профиль и применяет дефолты.
* perspective_subagent корректно фильтрует кластеры по классу источника и
  языку, помечает missing-перспективы.
* topic_brief command parser извлекает тему из строки `/topic_brief <text>`.
* run_topic_brief в `dry_run=True` собирает fallback-summary без запуска
  внешних скриптов.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
sys.path.insert(0, str(DIGEST_ROOT.parent))
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))


def test_digest_profile_from_yaml() -> None:
    from digest.engine.pipeline import DigestProfile

    with tempfile.TemporaryDirectory() as td:
        profile_path = Path(td) / "test.yaml"
        profile_path.write_text(
            """name: test
time_window: 6h
geographic_focus: ME
recipients: [a@b.com]
extras:
  k: v
""",
            encoding="utf-8",
        )
        profile = DigestProfile.from_yaml(profile_path)
        assert profile.name == "test"
        assert profile.time_window == "6h"
        assert profile.geographic_focus == "ME"
        assert profile.recipients == ["a@b.com"]
        assert profile.extras == {"k": "v"}
        assert "C1" in profile.source_classes


def test_perspective_subagent_filters_by_class_and_language() -> None:
    from perspective_subagent import assemble  # type: ignore

    clusters = [
        {
            "title": "Заявление МИД РФ",
            "summary": "C1 source",
            "sources": [{"name": "MID", "class": "C1", "url": "https://mid.ru/x", "language": "ru"}],
        },
        {
            "title": "Reuters analysis",
            "summary": "International",
            "sources": [{"name": "Reuters", "class": "C2", "url": "https://reuters.com/x", "language": "en"}],
        },
    ]
    perspectives = [
        {"id": "official", "label": "Off", "source_class_filter": ["C1"]},
        {"id": "international", "label": "Intl", "source_class_filter": ["C2", "C3"], "language_hint": "en"},
        {"id": "opposition", "label": "Opp", "source_class_filter": ["C2", "C3"], "language_hint": "ru"},
    ]
    result = assemble(clusters, perspectives)
    assert result["official"]["items"][0]["title"] == "Заявление МИД РФ"
    assert result["international"]["items"][0]["title"] == "Reuters analysis"
    assert result["opposition"]["missing"] is True


def test_topic_command_parser() -> None:
    """! Парсер /topic_brief должен корректно извлекать тему из разных форматов."""
    sys.path.insert(0, str(DIGEST_ROOT / "scripts"))
    from topic_brief_command_parser import parse_topic_brief_command

    cases = [
        ("/topic_brief реакция международного сообщества", "реакция международного сообщества"),
        ("/topic_brief@hermes_bot тема", "тема"),
        ("/topic_brief    с пробелами   ", "с пробелами"),
    ]
    for input_text, expected in cases:
        parsed = parse_topic_brief_command(input_text)
        assert parsed.topic.strip() == expected.strip(), f"input={input_text!r}"


def test_topic_brief_run_dry_run_fallback_summary() -> None:
    """! dry_run пропускает pipeline и собирает fallback-summary."""
    from digest.scripts import topic_brief_run as runner  # type: ignore

    fake_clusters = [
        {
            "title": "Кластер 1",
            "summary": "Описание 1",
            "sources": [{"name": "MID", "class": "C1", "url": "https://example/1", "language": "ru"}],
        }
    ]
    with tempfile.TemporaryDirectory() as td:
        runtime = Path(td) / "runtime/topic_brief"
        runtime.mkdir(parents=True)
        with (
            patch.object(runner, "RUNTIME_DIR", runtime),
            patch.object(runner, "_load_clusters", lambda: fake_clusters),
            patch.object(runner, "_send_email", lambda *a, **k: False),
            patch.object(runner, "_push_to_honcho", lambda *a, **k: False),
        ):
            result = runner.run_topic_brief(topic="тестовая тема", depth="normal", dry_run=True)
        assert result["topic"] == "тестовая тема"
        assert isinstance(result["summary"], str)


def test_topic_brief_email_offload_uses_outbox() -> None:
    """! _send_email должен класть письма в outbox, а не падать без credentials."""
    from digest.scripts import topic_brief_run as runner  # type: ignore

    captured = []

    def fake_enqueue(eml_path, recipient, subject="", job_id=""):
        captured.append((str(eml_path), recipient, subject, job_id))
        return "rec123"

    def fake_drain():
        return {"ok": True, "drained": 0}

    class _FakeMime:
        def __bytes__(self) -> bytes:
            return b"eml"

    fake_outbox = type(sys)("email_outbox")
    fake_outbox.enqueue = fake_enqueue  # type: ignore[attr-defined]
    fake_outbox.drain = fake_drain  # type: ignore[attr-defined]
    fake_repro = type(sys)("email_repro")
    fake_repro.build_mime = lambda env, draft, r: _FakeMime()  # type: ignore[attr-defined]
    with patch.dict(sys.modules, {"email_outbox": fake_outbox, "email_repro": fake_repro}):
        ok = runner._send_email(summary="hello world", topic="topic test", recipients=["x@y.com", "a@b.com"])
    assert ok
    assert len(captured) == 2
    assert all(c[1] in {"x@y.com", "a@b.com"} for c in captured)
