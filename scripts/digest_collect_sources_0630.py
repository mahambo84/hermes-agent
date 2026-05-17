#!/usr/bin/env python3
"""Профиль 05:30: полный каталог sources.yaml (200+), максимальная полнота."""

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
    sources = apply_collect_env("daily_full", mode="daily")
    apply_llm_selection_defaults()
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    from ensure_embedding_stack import ensure_embedding_stack  # noqa: E402

    emb_preflight = ensure_embedding_stack()
    print(f"## EMBEDDING_PREFLIGHT ok={emb_preflight.get('ok')} model={emb_preflight.get('model')}", flush=True)
    if not emb_preflight.get("ok") and not emb_preflight.get("skipped"):
        import json

        print(json.dumps(emb_preflight, ensure_ascii=False, indent=2), file=sys.stderr)
        raise SystemExit(2)
    print(f"## DIGEST_SOURCES_CATALOG path={sources} profile=daily_full slot=05:30", flush=True)
    collect_script = str(_SCRIPTS / "collect_sources.py")
    try:
        subprocess.run([sys.executable, collect_script], check=True)
    except subprocess.CalledProcessError as exc:
        print(f"collect_sources exited with code {exc.returncode}", file=sys.stderr, flush=True)
        raise SystemExit(exc.returncode) from exc
    except Exception:
        import traceback

        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1) from None
    mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    subprocess.run(
        [
            sys.executable,
            str(_SCRIPTS / "digest_pipeline_orchestrator.py"),
            "--mode",
            mode,
            "--backend",
            os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
        ],
        check=False,
    )
    runpy.run_path(str(_SCRIPTS / "assemble_digest.py"), run_name="__main__")
    from digest_editorial_runner import run_editorial_chain_subprocess  # noqa: E402

    run_editorial_chain_subprocess()
