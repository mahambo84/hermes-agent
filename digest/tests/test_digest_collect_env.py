"""Тесты digest_collect_env профилей."""

from __future__ import annotations

import os
import sys
from pathlib import Path

DIGEST_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))

from digest_collect_env import _PROFILE_BUDGETS, apply_collect_env  # noqa: E402


def test_daily_full_quality_timeouts() -> None:
    budgets = _PROFILE_BUDGETS["daily_full"]
    assert int(budgets["DIGEST_COLLECT_TIMEOUT_SEC"]) >= 5400
    assert int(budgets["DIGEST_MULTI_AGENT_TIMEOUT_SEC"]) >= 3600
    assert budgets.get("HERMES_DIGEST_WINDOW_HOURS") == "12"
    assert budgets.get("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC") == "0"


def test_topic_brief_full_profile_exists() -> None:
    assert "topic_brief_full" in _PROFILE_BUDGETS
    budgets = _PROFILE_BUDGETS["topic_brief_full"]
    assert int(budgets["DIGEST_COLLECT_TIMEOUT_SEC"]) >= 5400
    assert int(budgets["HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC"]) >= 1500


def test_load_hermes_dotenv_telegram_creds(monkeypatch) -> None:
  """После apply_collect_env в чистом env должны появиться TELEGRAM_API_* из .env."""
  for key in (
      "TELEGRAM_API_ID",
      "TELEGRAM_API_HASH",
      "HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC",
  ):
      monkeypatch.delenv(key, raising=False)
  apply_collect_env("daily_full", mode="daily")
  assert os.environ.get("TELEGRAM_API_ID", "").strip()
  assert os.environ.get("TELEGRAM_API_HASH", "").strip()
  assert os.environ.get("HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC") == "300"


def test_apply_collect_env_ingest_worker_defaults(monkeypatch) -> None:
    for key in (
        "HERMES_DIGEST_INGEST_QUEUE",
        "HERMES_DIGEST_INGEST_QUEUE_MODE",
        "HERMES_DIGEST_INGEST_BATCH",
        "HERMES_DIGEST_INGEST_MAX_BATCHES",
    ):
        monkeypatch.delenv(key, raising=False)
    apply_collect_env("daily_full", mode="daily")
    assert os.environ.get("HERMES_DIGEST_INGEST_QUEUE") == "1"
    assert os.environ.get("HERMES_DIGEST_INGEST_QUEUE_MODE") == "worker"
    assert int(os.environ.get("HERMES_DIGEST_INGEST_BATCH", "0")) >= 1
    assert int(os.environ.get("HERMES_DIGEST_INGEST_MAX_BATCHES", "0")) >= 1


def test_apply_collect_env_digest_v3_defaults() -> None:
    saved = {
        k: os.environ.get(k)
        for k in (
            "DIGEST_PUBLISH_BY_REGION",
            "DIGEST_REGION_BLOCKS",
            "DIGEST_BLOCK_MIN_SIGNIFICANCE",
            "DIGEST_BLOCKS_EDITORIAL",
            "DIGEST_OPS_TELEGRAM_CHAT_ID",
        )
    }
    try:
        for key in saved:
            os.environ.pop(key, None)
        apply_collect_env("daily_full", mode="daily")
        assert os.environ.get("DIGEST_PUBLISH_BY_REGION") == "1"
        assert "ukraine_line" in os.environ.get("DIGEST_REGION_BLOCKS", "")
        assert os.environ.get("DIGEST_BLOCK_MIN_SIGNIFICANCE") == "4"
        assert os.environ.get("DIGEST_BLOCKS_EDITORIAL") == "1"
        assert os.environ.get("DIGEST_OPS_TELEGRAM_CHAT_ID") == "607040221"
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val


def test_apply_collect_env_syncs_digest_window_hours(monkeypatch) -> None:
    monkeypatch.setenv("HERMES_DIGEST_WINDOW_HOURS", "24")
    monkeypatch.delenv("DIGEST_WINDOW_HOURS", raising=False)
    apply_collect_env("daily_full", mode="daily")
    assert os.environ.get("DIGEST_WINDOW_HOURS") == "24"


def test_apply_collect_env_daily_full_default_window_12(monkeypatch) -> None:
    for key in ("HERMES_DIGEST_WINDOW_HOURS", "DIGEST_WINDOW_HOURS"):
        monkeypatch.delenv(key, raising=False)
    apply_collect_env("daily_full", mode="daily")
    assert os.environ.get("HERMES_DIGEST_WINDOW_HOURS") == "12"
    assert os.environ.get("DIGEST_WINDOW_HOURS") == "12"


def test_apply_collect_env_topic_brief_full() -> None:
    import os

    os.environ.pop("HERMES_DIGEST_SOURCES_FILE", None)
    path = apply_collect_env("topic_brief_full", mode="topic_brief")
    assert path.name == "sources_operational_full.yaml"
    assert os.environ.get("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC") == "0"
    assert os.environ.get("HERMES_DIGEST_MODE") == "topic_brief"
    assert int(os.environ.get("DIGEST_COLLECT_TIMEOUT_SEC", "0")) >= 5400
