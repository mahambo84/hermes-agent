#!/usr/bin/env python3
"""Профиль 05:30: полный каталог sources.yaml (200+), максимальная полнота."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "digest" / "scripts"
_RUNTIME = Path(__file__).resolve().parent.parent / "digest" / "runtime"
sys.path.insert(0, str(_SCRIPTS))
from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: E402


def _orchestrator_completed_ok() -> bool:
    """True если оркестратор завершился с хотя бы одним обработанным событием."""
    diag_path = _RUNTIME / "pipeline_diagnostics_latest.json"
    if not diag_path.is_file():
        return True
    try:
        diag = json.loads(diag_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return True
    done = int(diag.get("events_done", 0) or 0)
    if done > 0:
        return True
    alerts = diag.get("alerts") or []
    if any("merge_skipped" in str(a) for a in alerts):
        return False
    return done > 0


if __name__ == "__main__":
    sources = apply_collect_env("daily_full", mode="daily")
    apply_llm_selection_defaults()
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    from ensure_embedding_stack import ensure_embedding_stack  # noqa: E402

    emb_preflight = ensure_embedding_stack()
    print(f"## EMBEDDING_PREFLIGHT ok={emb_preflight.get('ok')} model={emb_preflight.get('model')}", flush=True)
    if not emb_preflight.get("ok") and not emb_preflight.get("skipped"):
        import json as _json

        print(_json.dumps(emb_preflight, ensure_ascii=False, indent=2), file=sys.stderr)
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
    orch_proc = subprocess.run(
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
    print(f"## DIGEST_ORCHESTRATOR rc={orch_proc.returncode}", flush=True)
    if orch_proc.returncode != 0:
        print("## DIGEST_ORCHESTRATOR_DEGRADED orchestrator non-zero exit", flush=True)
    if not _orchestrator_completed_ok():
        print(
            "## DIGEST_ASSEMBLE_SKIPPED no orchestrator events completed; "
            "fix pipeline or resume before assemble/editorial",
            flush=True,
        )
        raise SystemExit(2)
    runpy.run_path(str(_SCRIPTS / "assemble_digest.py"), run_name="__main__")
    from digest_editorial_runner import run_editorial_chain_subprocess  # noqa: E402

    run_editorial_chain_subprocess()
