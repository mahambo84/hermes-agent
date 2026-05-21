#!/usr/bin/env python3
"""Shared post-assemble steps: region blocks or monolith cascade + editorial."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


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
