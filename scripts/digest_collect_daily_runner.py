#!/usr/bin/env python3
"""Shared daily Military Digest collect → orchestrator → assemble → editorial."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
import threading
import time
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent / "digest" / "scripts"
_RUNTIME = Path(__file__).resolve().parent.parent / "digest" / "runtime"
_ROOT = Path(__file__).resolve().parent.parent


def _prewarm_lmstudio_primary() -> None:
    """One-shot JIT load of the qwen primary (with idle TTL) before the orchestrator.

    The orchestrator spawns concurrent delegate-worker subprocesses; if several
    request the model before it is resident, LM Studio races their loads and may
    spawn a second instance (``qwen:2``). A single pre-warm chat loads exactly one
    instance up front - carrying ``ttl`` so it auto-unloads later - so every worker
    reuses it. Best-effort: never blocks the pipeline on failure.
    """
    if os.environ.get("DIGEST_LMSTUDIO_PREWARM", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        import urllib.request

        import yaml

        cfg = yaml.safe_load((_ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
        model_cfg = cfg.get("model") or {}
        if str(model_cfg.get("provider") or "").strip().lower() != "lmstudio":
            return
        base_url = str(model_cfg.get("base_url") or "").rstrip("/")
        model_id = str(model_cfg.get("default") or "")
        if not base_url or not model_id:
            return
        body: dict = {
            "model": model_id,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "temperature": 0,
            "stream": False,
        }
        ttl_raw = os.environ.get("HERMES_LMSTUDIO_IDLE_TTL_SECONDS", "").strip()
        if ttl_raw.isdigit() and int(ttl_raw) > 0:
            body["ttl"] = int(ttl_raw)
        api_key = os.environ.get("LMSTUDIO_API_KEY", "lm-studio")
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180):  # noqa: S310
            pass
        print(f"## DIGEST_LMSTUDIO_PREWARM model={model_id} ttl={body.get('ttl', '-')}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"## DIGEST_LMSTUDIO_PREWARM_SKIPPED {exc}", flush=True)


def _lmstudio_management_base() -> str:
    """Derive the LM Studio native management base (``/api/v1``) from model.base_url."""
    import yaml

    cfg = yaml.safe_load((_ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
    base_url = str((cfg.get("model") or {}).get("base_url") or "").strip().rstrip("/")
    if not base_url:
        return ""
    if base_url.endswith("/v1"):
        return base_url[:-3].rstrip("/") + "/api/v1"
    return base_url + "/api/v1"


def _unload_all_lmstudio_llms() -> None:
    """Guarantee the GPU slot is free after the run: unload every loaded LLM instance.

    The blocks final-redactor already swaps qwen out for Vikhr and unloads Vikhr, but
    a guaranteed sweep at the end covers paths where the redactor was skipped or where
    publishing JIT-reloaded a model. Embedding models are left to their own idle TTL.
    """
    if os.environ.get("DIGEST_LMSTUDIO_UNLOAD_AFTER", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        import urllib.request

        mgmt = _lmstudio_management_base()
        if not mgmt:
            return
        req = urllib.request.Request(f"{mgmt}/models", method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            doc = json.loads(resp.read().decode("utf-8"))
        instance_ids: list[str] = []
        for model in doc.get("models", []) or []:
            if model.get("type") != "llm":
                continue
            for inst in model.get("loaded_instances") or []:
                if inst.get("id"):
                    instance_ids.append(str(inst["id"]))
        for instance_id in instance_ids:
            try:
                ureq = urllib.request.Request(
                    f"{mgmt}/models/unload",
                    data=json.dumps({"instance_id": instance_id}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(ureq, timeout=30):  # noqa: S310
                    pass
            except Exception:  # noqa: BLE001
                continue
        print(f"## DIGEST_LMSTUDIO_UNLOAD_AFTER unloaded={instance_ids}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"## DIGEST_LMSTUDIO_UNLOAD_AFTER_SKIPPED {exc}", flush=True)


def _find_resumable_run_id() -> str | None:
    """Return latest pipeline run_id with unfinished item_status entries."""
    explicit = os.environ.get("DIGEST_PIPELINE_RESUME_RUN_ID", "").strip()
    if explicit:
        return explicit
    if os.environ.get("HERMES_DIGEST_ORCHESTRATOR_RESUME", "0").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return None
    pipe = _RUNTIME / "pipeline"
    if not pipe.is_dir():
        return None
    run_dirs = sorted(
        (p for p in pipe.iterdir() if p.is_dir() and p.name[:1].isdigit()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for run_dir in run_dirs[:8]:
        manifest_path = run_dir / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        statuses = manifest.get("item_status") or {}
        if not statuses:
            continue
        if any(str(st) not in {"done", "error"} for st in statuses.values()):
            return run_dir.name
    return None


def orchestrator_completed_ok(*, since_epoch: float | None = None) -> bool:
    """True if orchestrator finished with at least one processed event.

    When ``since_epoch`` is set (``time.time()`` captured before the orchestrator
    subprocess), ignore stale diagnostics left from a previous run.
    """
    diag_path = _RUNTIME / "pipeline_diagnostics_latest.json"
    if not diag_path.is_file():
        return since_epoch is None
    if since_epoch is not None:
        try:
            if diag_path.stat().st_mtime < since_epoch:
                return False
        except OSError:
            return False
    try:
        diag = json.loads(diag_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return since_epoch is None
    alerts = diag.get("alerts") or []
    if any("merge_skipped" in str(a) for a in alerts):
        return False
    done = int(diag.get("events_done", 0) or 0)
    return done > 0


_COLLECT_HEARTBEAT_INTERVAL_SEC = 150


def _run_collect_sources_with_heartbeat(
    *,
    collect_script: str,
    collect_log: Path,
    slot_label: str,
) -> int:
    """Run collect_sources with cron-visible stdout heartbeats during long silent stages."""
    stop_event = threading.Event()
    started = time.time()
    last_log_size = 0

    def _heartbeat_loop() -> None:
        nonlocal last_log_size
        while not stop_event.wait(_COLLECT_HEARTBEAT_INTERVAL_SEC):
            elapsed = int(time.time() - started)
            log_growth = 0
            try:
                log_growth = max(0, collect_log.stat().st_size - last_log_size)
                last_log_size = collect_log.stat().st_size
            except OSError:
                pass
            print(
                f"## DIGEST_COLLECT_HEARTBEAT slot={slot_label} elapsed_sec={elapsed} "
                f"log_growth_bytes={log_growth}",
                flush=True,
            )

    heartbeat = threading.Thread(target=_heartbeat_loop, name="digest-collect-heartbeat", daemon=True)
    try:
        with collect_log.open("a", encoding="utf-8") as collect_out:
            collect_out.write(
                f"\n## COLLECT_STDOUT slot={slot_label} started={time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())}\n"
            )
            collect_out.flush()
            try:
                last_log_size = collect_log.stat().st_size
            except OSError:
                last_log_size = 0
            heartbeat.start()
            proc = subprocess.Popen(
                [sys.executable, collect_script],
                stdout=collect_out,
                stderr=subprocess.STDOUT,
            )
            rc = proc.wait()
    except Exception:
        import traceback

        traceback.print_exc(file=sys.stderr)
        return 1
    finally:
        stop_event.set()
        heartbeat.join(timeout=5)
    return int(rc)


def run_daily_slot(slot_label: str) -> int:
    sys.path.insert(0, str(_SCRIPTS))
    from digest_pipeline_lock import (  # noqa: WPS433
        EXIT_LOCKED,
        acquire_pipeline_lock,
        format_locked_message,
    )

    digest_mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    with acquire_pipeline_lock(digest_mode) as lock_acquired:
        if not lock_acquired:
            print(format_locked_message(slot_label=slot_label, mode=digest_mode), flush=True)
            return EXIT_LOCKED
        return _run_daily_slot_locked(slot_label)


def _run_daily_slot_locked(slot_label: str) -> int:
    sys.path.insert(0, str(_SCRIPTS))
    from digest_collect_env import apply_collect_env, apply_llm_selection_defaults  # noqa: WPS433

    sources = apply_collect_env("daily_full", mode="daily")
    apply_llm_selection_defaults()
    os.environ.setdefault("HERMES_HYBRID_REVIEW_THRESHOLD", "0.75")
    from ensure_embedding_stack import ensure_embedding_stack  # noqa: WPS433

    emb_preflight = ensure_embedding_stack()
    print(
        f"## EMBEDDING_PREFLIGHT ok={emb_preflight.get('ok')} model={emb_preflight.get('model')}",
        flush=True,
    )
    if not emb_preflight.get("ok") and not emb_preflight.get("skipped"):
        strict = os.environ.get("DIGEST_EMBEDDING_PREFLIGHT_STRICT", "0").strip().lower()
        if strict in ("1", "true", "yes", "on"):
            print(json.dumps(emb_preflight, ensure_ascii=False, indent=2), file=sys.stderr)
            return 2
        print(
            "## EMBEDDING_PREFLIGHT_DEGRADED continuing without embeddings "
            f"reason={emb_preflight.get('reason')}",
            flush=True,
        )
    print(
        f"## DIGEST_SOURCES_CATALOG path={sources} profile=daily_full slot={slot_label}",
        flush=True,
    )
    print(f"## DIGEST_WINDOW_HOURS {os.environ.get('HERMES_DIGEST_WINDOW_HOURS', 'default')}", flush=True)

    collect_script = str(_SCRIPTS / "collect_sources.py")
    collect_log = _RUNTIME / "collect_sources_stdout_latest.log"
    collect_rc = _run_collect_sources_with_heartbeat(
        collect_script=collect_script,
        collect_log=collect_log,
        slot_label=slot_label,
    )
    if collect_rc != 0:
        if collect_rc > 0:
            print(f"collect_sources exited with code {collect_rc}", file=sys.stderr, flush=True)
        return int(collect_rc)

    mode = os.environ.get("HERMES_DIGEST_MODE", "daily")
    orch_argv = [
        sys.executable,
        str(_SCRIPTS / "digest_pipeline_orchestrator.py"),
        "--mode",
        mode,
        "--backend",
        os.environ.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate"),
    ]
    resume_run_id = _find_resumable_run_id()
    if resume_run_id:
        print(f"## DIGEST_ORCHESTRATOR_RESUME run_id={resume_run_id}", flush=True)
        orch_argv.extend(["--resume", resume_run_id])
    # * Pre-warm a single qwen instance (with TTL) so concurrent workers don't race a load.
    _prewarm_lmstudio_primary()
    orch_started = time.time()
    orch_proc = subprocess.run(orch_argv, check=False)
    print(f"## DIGEST_ORCHESTRATOR rc={orch_proc.returncode}", flush=True)
    if orch_proc.returncode != 0:
        print("## DIGEST_ORCHESTRATOR_DEGRADED orchestrator non-zero exit", flush=True)
    if not orchestrator_completed_ok(since_epoch=orch_started):
        print(
            "## DIGEST_ASSEMBLE_SKIPPED no orchestrator events completed; "
            "fix pipeline or resume before assemble/editorial",
            flush=True,
        )
        return 2

    from digest_post_assemble import run_assemble_digest, run_post_assemble  # noqa: WPS433

    run_assemble_digest()
    primary_rc, editorial_rc = run_post_assemble(mode=os.environ.get("HERMES_DIGEST_MODE", "daily"))
    if primary_rc != 0 or editorial_rc != 0:
        print(
            f"## DIGEST_PIPELINE_DEGRADED slot={slot_label} "
            f"primary_rc={primary_rc} editorial_rc={editorial_rc}",
            flush=True,
        )
        # * Free the GPU slot even on a degraded pipeline.
        _unload_all_lmstudio_llms()
        return 2 if primary_rc != 0 else editorial_rc
    print("## DIGEST_PIPELINE_COMPLETE slot={}".format(slot_label), flush=True)
    if _publish_after_pipeline_enabled():
        pub_rc = _run_telegram_publish_after_pipeline()
        print(f"## DIGEST_TELEGRAM_PUBLISH_AFTER_PIPELINE rc={pub_rc}", flush=True)
    # * Guarantee an empty GPU slot after the run (covers redactor-skipped / JIT-reload paths).
    _unload_all_lmstudio_llms()
    return 0


def _publish_after_pipeline_enabled() -> bool:
    raw = os.environ.get("DIGEST_PUBLISH_AFTER_PIPELINE", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _run_telegram_publish_after_pipeline() -> int:
    """Deliver fresh region blocks when collect finished successfully."""
    publish_script = Path(__file__).resolve().parent / "digest_telegram_publish_direct.py"
    if not publish_script.is_file():
        print(f"## DIGEST_TELEGRAM_PUBLISH_SKIP missing={publish_script}", flush=True)
        return 0
    env = os.environ.copy()
    env.setdefault("DIGEST_TELEGRAM_BOT_API", "1")
    env.setdefault("DIGEST_PUBLISH_BY_REGION", "1")
    proc = subprocess.run(
        [sys.executable, str(publish_script)],
        cwd=str(Path(__file__).resolve().parent.parent),
        env=env,
        check=False,
    )
    return int(proc.returncode)


if __name__ == "__main__":
    import sys

    slot = os.environ.get("DIGEST_COLLECT_SLOT_LABEL", "daily")
    raise SystemExit(run_daily_slot(slot))
