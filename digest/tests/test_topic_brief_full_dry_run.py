"""Dry-run полного topic-brief pipeline."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

DIGEST_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DIGEST_ROOT / "scripts"))
sys.path.insert(0, str(DIGEST_ROOT.parent))


def test_run_topic_brief_full_dry_run() -> None:
    from digest.scripts import topic_brief_run as runner  # type: ignore

    with tempfile.TemporaryDirectory() as td:
        runtime = Path(td) / "runtime/topic_brief"
        runtime.mkdir(parents=True)
        with (
            patch.object(runner, "RUNTIME_DIR", runtime),
            patch.object(runner, "_send_email", lambda *a, **k: False),
            patch.object(runner, "_push_to_honcho", lambda *a, **k: False),
        ):
            result = runner.run_topic_brief(
                topic="тестовая тема Gaza",
                depth="full",
                dry_run=True,
            )
        assert result["ok"] is True
        assert result["depth"] == "full"
        assert result["topic"] == "тестовая тема Gaza"
        assert result.get("run_dir")


def test_manifest_after_full_dry_run_structure() -> None:
    from digest.scripts import topic_brief_run as runner  # type: ignore

    with tempfile.TemporaryDirectory() as td:
        runtime = Path(td) / "runtime/topic_brief"
        runtime.mkdir(parents=True)
        with (
            patch.object(runner, "RUNTIME_DIR", runtime),
            patch.object(runner, "_send_email", lambda *a, **k: False),
            patch.object(runner, "_push_to_honcho", lambda *a, **k: False),
        ):
            result = runner.run_topic_brief(topic="smoke", depth="full", dry_run=True)
        manifest_path = Path(result["run_dir"]) / "manifest.json"
        assert manifest_path.exists()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest.get("dry_run") is True
