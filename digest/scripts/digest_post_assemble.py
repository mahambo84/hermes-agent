#!/usr/bin/env python3
"""Shared post-assemble steps: region blocks or monolith cascade + editorial."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
BLOCKS_FILE = SCRIPTS_DIR.parent / "runtime" / "digest_blocks_latest.json"


def _run_blocks_editorial() -> None:
    import os

    if os.environ.get("DIGEST_BLOCKS_EDITORIAL", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from digest_blocks_editorial import run_blocks_editorial  # noqa: WPS433

        run_blocks_editorial()
    except Exception:
        return


def _block_regen_enabled() -> bool:
    import os

    raw = os.environ.get("DIGEST_BLOCK_REGEN", "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    if os.environ.get("DIGEST_QUALITY_ROLLOUT_ACTIVE", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        try:
            return int(os.environ.get("DIGEST_QUALITY_ROLLOUT_PHASE", "0") or 0) >= 2
        except ValueError:
            return False
    return False


def _run_block_regen() -> None:
    if not _block_regen_enabled():
        return
    try:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from digest_block_regen import run_block_regen  # noqa: WPS433

        run_block_regen()
    except Exception:
        return


def _run_blocks_final_redactor() -> None:
    """Independent local proofreading pass (Vikhr) over region blocks."""
    import os

    if os.environ.get("DIGEST_BLOCKS_FINAL_REDACTOR", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from digest_blocks_final_redactor import run_blocks_final_redactor  # noqa: WPS433

        run_blocks_final_redactor()
    except Exception:
        return


def _run_quality_report() -> None:
    try:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from digest_quality_report import write_quality_report  # noqa: WPS433

        write_quality_report()
    except Exception:
        return


def _apply_blocks_lexicon_pass() -> None:
    """Final polish pass on blocks artifact (idempotent)."""
    if not BLOCKS_FILE.is_file():
        return
    try:
        import json

        from digest_content_quality import finalize_blocks_payload  # noqa: WPS433

        data = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        data = finalize_blocks_payload(data)
        BLOCKS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        return


def run_post_assemble(*, mode: str | None = None) -> tuple[int, int]:
    """
    Run assemble_digest already done; return (primary_rc, secondary_rc).
    primary: blocks or cascade; secondary: editorial (0 if skipped).
    """
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    digest_mode = mode or __import__("os").environ.get("HERMES_DIGEST_MODE", "daily")
    from digest_blocks_assembly import region_blocks_enabled  # noqa: WPS433

    if region_blocks_enabled():
        from digest_blocks_runner import run_blocks_assembly_subprocess  # noqa: WPS433

        blocks_rc = run_blocks_assembly_subprocess(mode=digest_mode)
        if blocks_rc == 0:
            _apply_blocks_lexicon_pass()
            _run_blocks_editorial()
            _run_block_regen()
            _run_blocks_final_redactor()
            _run_quality_report()
            return blocks_rc, 0
        from digest_assembly_runner import run_assembly_cascade_subprocess  # noqa: WPS433
        from digest_editorial_runner import run_editorial_chain_subprocess  # noqa: WPS433

        cascade_rc = run_assembly_cascade_subprocess(mode=digest_mode)
        editorial_rc = run_editorial_chain_subprocess()
        return cascade_rc, editorial_rc

    from digest_assembly_runner import run_assembly_cascade_subprocess  # noqa: WPS433
    from digest_editorial_runner import run_editorial_chain_subprocess  # noqa: WPS433

    cascade_rc = run_assembly_cascade_subprocess(mode=digest_mode)
    editorial_rc = run_editorial_chain_subprocess()
    return cascade_rc, editorial_rc


def run_assemble_digest() -> None:
    runpy.run_path(str(SCRIPTS_DIR / "assemble_digest.py"), run_name="__main__")
