"""Тесты topic_event_filter (keyword prefilter, без LLM)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

DIGEST_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))

from topic_event_filter import filter_events, prefilter_events  # noqa: E402


def _sample_evidence() -> dict:
    return {
        "events": [
            {
                "event_id": "ev_1",
                "title": "Israel strikes Gaza apartment building",
                "source_feed": "https://www.aljazeera.com/rss",
            },
            {
                "event_id": "ev_2",
                "title": "McDonald trademark registration in EU",
                "source_feed": "https://example.com/rss",
            },
            {
                "event_id": "ev_3",
                "title": "Gaza humanitarian corridor talks",
                "source_feed": "https://example.com/rss",
            },
        ],
        "events_total": 3,
    }


def test_prefilter_gaza_topic() -> None:
    events = _sample_evidence()["events"]
    passed, _ = prefilter_events(events, ["gaza", "israel"])
    ids = {e["event_id"] for e in passed}
    assert "ev_1" in ids
    assert "ev_3" in ids
    assert "ev_2" not in ids


def test_filter_events_no_llm() -> None:
    out = filter_events(
        _sample_evidence(),
        topic_query="Gaza strikes",
        keywords=["gaza", "strikes"],
        use_llm=False,
    )
    assert out["events_total"] >= 1
    assert all("gaza" in (e.get("title") or "").lower() or "israel" in (e.get("title") or "").lower() for e in out["events"])


def test_filter_cli_output_shape(tmp_path: Path) -> None:
    inp = tmp_path / "ev.json"
    out = tmp_path / "filtered.json"
    inp.write_text(json.dumps(_sample_evidence()), encoding="utf-8")
    import subprocess

    rc = subprocess.run(
        [
            sys.executable,
            str(DIGEST_ROOT / "scripts/topic_event_filter.py"),
            "--topic",
            "Gaza",
            "--input",
            str(inp),
            "--output",
            str(out),
            "--no-llm",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rc.returncode == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "event_ids" in data
    assert data["events_total"] >= 1
