#!/usr/bin/env python3
"""Недельная сводка: operational catalog (без websites)."""

from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "digest" / "scripts"
sys.path.insert(0, str(_SCRIPTS))
from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: E402


if __name__ == "__main__":
    sources = apply_collect_env("weekly_full", mode="weekly")
    apply_llm_selection_defaults()
    from ensure_embedding_stack import ensure_embedding_stack  # noqa: E402

    emb_preflight = ensure_embedding_stack()
    print(f"## EMBEDDING_PREFLIGHT ok={emb_preflight.get('ok')} model={emb_preflight.get('model')}", flush=True)
    if not emb_preflight.get("ok") and not emb_preflight.get("skipped"):
        import json as _json

        print(_json.dumps(emb_preflight, ensure_ascii=False, indent=2), file=sys.stderr)
        raise SystemExit(2)
    print(f"## DIGEST_SOURCES_CATALOG path={sources} profile=weekly_full", flush=True)
    runpy.run_path(str(_SCRIPTS / "collect_sources.py"), run_name="__main__")
    mode = os.environ.get("HERMES_DIGEST_MODE", "weekly")
    subprocess.run(
        [
            sys.executable,
            str(_SCRIPTS / "digest_pipeline_orchestrator.py"),
            "--mode",
            mode,
            "--backend",
            os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
        ],
        check=True,
    )
    from digest_post_assemble import run_assemble_digest, run_post_assemble  # noqa: E402

    run_assemble_digest()
    run_post_assemble(mode=mode)
