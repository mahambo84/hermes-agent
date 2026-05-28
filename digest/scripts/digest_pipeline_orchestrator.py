#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Оркестратор мультиагентного конвейера дайджеста по событиям evidence.

* Читает digest/runtime/evidence_table_latest.json.
* Пишет артефакты в digest/runtime/pipeline/<run_id>/ (см. pipeline/README.md).
* В режиме backend=stub — детерминированные стадии без LLM; hermes_delegate — delegate_task (Hermes).
* По завершении обновляет news_assessments_latest.json (сохраняет обёртку availability при наличии).

Примеры:
  python3 digest/scripts/digest_pipeline_orchestrator.py --mode daily
  python3 digest/scripts/digest_pipeline_orchestrator.py --resume 20260115T120000Z_ab12cd34
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
PIPELINE_ROOT = RUNTIME_DIR / "pipeline"
EVIDENCE_FILE = RUNTIME_DIR / "evidence_table_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
ORCHESTRATOR_DIAGNOSTICS_FILE = RUNTIME_DIR / "pipeline_diagnostics_latest.json"
AUTHOR_RETRY_MAX = int(os.getenv("DIGEST_ORCHESTRATOR_AUTHOR_RETRIES", "2").strip() or "2")
AUTHOR_RETRY_BACKOFF_SEC = float(os.getenv("DIGEST_ORCHESTRATOR_AUTHOR_RETRY_BACKOFF_SEC", "3").strip() or "3")


def _orchestrator_parallel_workers() -> int:
    raw = os.getenv("DIGEST_ORCHESTRATOR_PARALLEL_WORKERS", "4").strip() or "4"
    try:
        return max(1, min(16, int(raw)))
    except ValueError:
        return 4

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from digest_stage_runner import (  # noqa: E402
    build_final_assessment,
    run_pipeline_stages_delegate,
)
from digest_governance import (  # noqa: E402
    ROLE_CONTRACTS,
    build_requirements_compliance,
    write_registry_artifacts,
    write_requirements_compliance,
)

HERMES_ROOT = Path(os.environ.get("HERMES_REPO_ROOT", str(DIGEST_ROOT.parent))).resolve()

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_queue(
    run_dir: Path,
    record: dict[str, Any],
    *,
    io_lock: threading.Lock | None = None,
) -> None:
    path = run_dir / "queue.jsonl"
    line = json.dumps({"ts_utc": _utc_now_iso(), **record}, ensure_ascii=False)

    def _write() -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    if io_lock is not None:
        with io_lock:
            _write()
    else:
        _write()


def _load_manifest(run_dir: Path) -> dict[str, Any]:
    p = run_dir / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _append_critique(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _new_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = os.urandom(4).hex()
    return f"{ts}_{suffix}"


def load_evidence() -> dict[str, Any]:
    if not EVIDENCE_FILE.is_file():
        raise FileNotFoundError(f"Нет файла evidence: {EVIDENCE_FILE}")
    return json.loads(EVIDENCE_FILE.read_text(encoding="utf-8"))


def _resolve_effective_backend(manifest: dict[str, Any], cli_backend: str) -> str:
    env_b = (os.environ.get("DIGEST_PIPELINE_BACKEND") or "").strip().lower()
    if env_b in ("stub", "hermes_delegate"):
        return env_b
    raw = (manifest.get("backend") or cli_backend or "stub").strip().lower()
    if raw in ("stub", "hermes_delegate"):
        return raw
    return "stub"


def _orchestrator_fail_fast() -> bool:
    return os.getenv("DIGEST_ORCHESTRATOR_FAIL_FAST", "0").strip().lower() in {"1", "true", "yes", "on"}


def _author_failure(exc: BaseException | None, stages_out: dict[str, dict[str, Any]] | None) -> bool:
    if exc is not None:
        msg = str(exc).lower()
        if "event_author" in msg or "author_payload" in msg:
            return True
    if not stages_out:
        return False
    author = stages_out.get("event_author") or {}
    if author.get("status") in {"error", "skipped"}:
        return True
    payload = author.get("payload")
    return not isinstance(payload, dict) or not payload


def process_one_event(
    run_dir: Path,
    event: dict[str, Any],
    manifest: dict[str, Any],
    max_critique: int,
    backend: str,
    *,
    author_retry: bool = False,
    io_lock: threading.Lock | None = None,
) -> dict[str, Any]:
    """Strict-каскад события без fallback."""
    eid = str(event.get("event_id") or "")
    item_dir = run_dir / "items" / eid
    item_dir.mkdir(parents=True, exist_ok=True)
    _write_json(item_dir / "event_in.json", event)

    _append_queue(run_dir, {"event_id": eid, "action": "enqueue"}, io_lock=io_lock)

    if backend != "hermes_delegate":
        raise RuntimeError("strict mode requires backend=hermes_delegate")

    stages_out = run_pipeline_stages_delegate(event, item_dir, author_retry=author_retry)
    role_order = ("event_author", "event_editor", "event_critic", "event_analyst")
    author_out = stages_out.get("event_author") or {}
    if author_out.get("status") != "ok":
        raise RuntimeError(f"strict role failed: event_author")
    author_payload = author_out.get("payload")
    if not isinstance(author_payload, dict) or not author_payload:
        raise RuntimeError("strict role empty payload: event_author")

    for role in role_order:
        out = stages_out.get(role) or {}
        if role == "event_author" and out.get("status") != "ok":
            raise RuntimeError(f"strict role failed: {role}")
        if out.get("status") != "ok":
            logger.warning(
                "Event %s: role %s status=%s after normalize — writing artifact anyway",
                eid,
                role,
                out.get("status"),
            )
        _write_json(item_dir / f"stage_{role}.json", out)
        _append_queue(
            run_dir,
            {"event_id": eid, "action": "role_done", "role": role, "status": out.get("status")},
            io_lock=io_lock,
        )

    author_payload = (stages_out.get("event_author") or {}).get("payload") or {}
    analyst_payload = (stages_out.get("event_analyst") or {}).get("payload") or {}
    critic_payload = (stages_out.get("event_critic") or {}).get("payload") or {}

    for role_key, role_stage in ROLE_CONTRACTS.items():
        if role_key.startswith("digest_"):
            continue
        if role_key not in ("event_author", "event_editor", "event_critic", "event_analyst"):
            continue
        if role_key not in stages_out:
            raise RuntimeError(f"missing role output: {role_key}")
        if not isinstance(stages_out[role_key].get("payload"), dict):
            raise RuntimeError(f"invalid payload for role: {role_key}")

    enrich_like = {
        "payload": {
            "title": author_payload.get("title") or event.get("title"),
            "source_url": author_payload.get("source_url") or event.get("source_url"),
            "source_feed": event.get("source_feed"),
            "cluster_domains": event.get("cluster_domains", []),
            "requires_verification": bool(analyst_payload.get("requires_verification") or event.get("requires_verification")),
        }
    }
    analyze_like = {
        "payload": {
            "thesis": author_payload.get("thesis") or event.get("title"),
            "significance_1_10": int(analyst_payload.get("significance_1_10", event.get("significance_1_10", 5)) or 5),
            "novelty": analyst_payload.get("novelty") or event.get("novelty", "new_event"),
            "confidence": float(analyst_payload.get("confidence", event.get("confidence", 0.5)) or 0.5),
        }
    }
    validate_like = {
        "payload": {
            "ok": bool(critic_payload.get("approved", True)),
            "issues": critic_payload.get("notes", []) if isinstance(critic_payload.get("notes"), list) else [],
        }
    }
    if not bool(critic_payload.get("approved", False)):
        event = {**event, "requires_verification": True}
    final = build_final_assessment(event, {"enrich": enrich_like, "analyze": analyze_like, "validate": validate_like}, pipeline_backend=backend)
    if not bool(critic_payload.get("approved", False)):
        final["requires_verification"] = True
        meta = final.get("pipeline_meta") or {}
        meta["strict_rejected"] = True
        final["pipeline_meta"] = meta

    compliance = build_requirements_compliance(
        run_id=run_dir.name,
        mode=manifest.get("digest_mode", "daily"),
        event=event,
        final_assessment=final,
        critic_payload=critic_payload,
    )
    _write_json(item_dir / "requirements_compliance.json", compliance)
    if io_lock is not None:
        with io_lock:
            write_requirements_compliance(compliance)
    else:
        write_requirements_compliance(compliance)

    _write_json(item_dir / "final_assessment.json", final)
    if io_lock is not None:
        with io_lock:
            manifest["item_status"][eid] = "done"
            _save_manifest(run_dir, manifest)
    else:
        manifest["item_status"][eid] = "done"
        _save_manifest(run_dir, manifest)
    _append_queue(run_dir, {"event_id": eid, "action": "done"}, io_lock=io_lock)
    return final


def _try_process_event_with_retries(
    run_dir: Path,
    eid: str,
    event: dict[str, Any],
    manifest: dict[str, Any],
    max_critique: int,
    backend: str,
    *,
    io_lock: threading.Lock | None = None,
) -> tuple[dict[str, Any] | None, BaseException | None]:
    """Обрабатывает одно событие с ретраями author; без обновления manifest при ошибке."""
    last_exc: BaseException | None = None
    for attempt in range(max(1, AUTHOR_RETRY_MAX + 1)):
        try:
            final = process_one_event(
                run_dir,
                event,
                manifest,
                max_critique,
                backend,
                author_retry=attempt > 0,
                io_lock=io_lock,
            )
            return final, None
        except Exception as exc:
            last_exc = exc
            if attempt < AUTHOR_RETRY_MAX and _author_failure(exc, None):
                time.sleep(AUTHOR_RETRY_BACKOFF_SEC * (attempt + 1))
                _append_queue(
                    run_dir,
                    {
                        "event_id": eid,
                        "action": "author_retry",
                        "attempt": attempt + 1,
                        "reason": str(exc),
                    },
                    io_lock=io_lock,
                )
                continue
            return None, last_exc
    return None, last_exc


def _expand_final_items(final_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split multi-topic assessments before merge (preserve events, no reject)."""
    try:
        from digest_thesis_validator import expand_assessment_rows  # noqa: WPS433
    except ImportError:
        return final_items
    expanded: list[dict[str, Any]] = []
    for item in final_items:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("news_id") or item.get("event_id") or "")
        expanded.extend(expand_assessment_rows(item, event_id=eid))
    return expanded if expanded else final_items


def merge_news_assessments(final_items: list[dict[str, Any]], evidence: dict[str, Any]) -> dict[str, Any]:
    """Собирает payload news_assessments_latest.json."""
    final_items = _expand_final_items(final_items)
    prior: dict[str, Any] = {}
    if ASSESSMENTS_FILE.is_file():
        try:
            prior = json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            prior = {}

    out = {
        "generated_at_utc": _utc_now_iso(),
        "report_type": evidence.get("report_type", "daily"),
        "source_availability_report": prior.get("source_availability_report")
        or {
            "generated_at": _utc_now_iso(),
            "overall_status": "ok",
            "note": "",
            "sources": [],
        },
        "style_profiles": prior.get("style_profiles")
        or {
            "official_statement": {"sentence_words_min": 15, "sentence_words_max": 25},
            "media_analytic": {"sentence_words_min": 20, "sentence_words_max": 35},
        },
        "attribution_markers": prior.get("attribution_markers")
        or ["по данным", "согласно", "как заявил", "according to", "as stated"],
        "news_assessments": final_items,
        "pipeline_run": {
            "orchestrator": "digest_pipeline_orchestrator",
            "merged_at_utc": _utc_now_iso(),
        },
    }
    return out


def run_pipeline(
    *,
    mode: str,
    resume_run_id: str | None,
    max_critique: int,
    limit_events: int | None,
    cli_backend: str,
) -> dict[str, Any]:
    write_registry_artifacts()
    evidence = load_evidence()
    window_hours = int(evidence.get("window_hours", 48))
    diagnostics: dict[str, Any] = {
        "started_at_utc": _utc_now_iso(),
        "mode": mode,
        "status_label": "SUCCESS",
        "alerts": [],
        "contracts": [],
        "orchestrator_parallel_workers": _orchestrator_parallel_workers(),
    }

    if resume_run_id:
        run_dir = PIPELINE_ROOT / resume_run_id
        if not run_dir.is_dir():
            raise FileNotFoundError(f"Нет каталога прогона: {run_dir}")
        manifest = _load_manifest(run_dir)
    else:
        run_id = _new_run_id()
        run_dir = PIPELINE_ROOT / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        event_ids = [str(e.get("event_id")) for e in evidence.get("events", []) if e.get("event_id")]
        if limit_events is not None and limit_events > 0:
            event_ids = event_ids[:limit_events]
        manifest = {
            "schema_version": 1,
            "run_id": run_dir.name,
            "created_at_utc": _utc_now_iso(),
            "digest_mode": mode,
            "window_hours": window_hours,
            "event_ids": event_ids,
            "item_status": {eid: "pending" for eid in event_ids},
            "critique_max_rounds": max_critique,
            "backend": _resolve_effective_backend({}, cli_backend),
        }
        _save_manifest(run_dir, manifest)
        (run_dir / "queue.jsonl").write_text("", encoding="utf-8")
        _append_queue(run_dir, {"action": "run_start", "run_id": manifest["run_id"]})
        if not event_ids:
            diagnostics["status_label"] = "DEGRADED"
            diagnostics["alerts"].append("no_event_ids_from_evidence")
            diagnostics["contracts"].append({"name": "event_ids_non_empty", "ok": False, "details": "event_ids=[]"})

    events_by_id = {str(e.get("event_id")): e for e in evidence.get("events", []) if e.get("event_id")}
    finals: list[dict[str, Any]] = []

    effective_backend = _resolve_effective_backend(manifest, cli_backend)
    manifest["backend"] = effective_backend
    _save_manifest(run_dir, manifest)

    error_count = sum(1 for st in manifest.get("item_status", {}).values() if st == "error")
    io_lock = threading.Lock()
    parallel_workers = _orchestrator_parallel_workers()
    pending_eids: list[str] = []

    for eid in manifest["event_ids"]:
        if manifest["item_status"].get(eid) == "done":
            final_path = run_dir / "items" / eid / "final_assessment.json"
            if final_path.is_file():
                finals.append(json.loads(final_path.read_text(encoding="utf-8")))
            continue
        if eid not in events_by_id:
            with io_lock:
                manifest["item_status"][eid] = "error"
                manifest["last_error"] = f"missing_event:{eid}"
                error_count += 1
                _save_manifest(run_dir, manifest)
            _append_queue(
                run_dir,
                {"event_id": eid, "action": "error", "reason": "missing_event"},
                io_lock=io_lock,
            )
            continue
        pending_eids.append(eid)

    def _mark_event_error(eid: str, exc: BaseException | None) -> None:
        nonlocal error_count
        with io_lock:
            manifest["item_status"][eid] = "error"
            err_msg = str(exc) if exc else "unknown"
            manifest["last_error"] = err_msg
            error_count += 1
            _save_manifest(run_dir, manifest)
        _append_queue(
            run_dir,
            {"event_id": eid, "action": "error", "reason": err_msg},
            io_lock=io_lock,
        )

    if pending_eids and parallel_workers <= 1:
        for eid in pending_eids:
            fa, last_exc = _try_process_event_with_retries(
                run_dir,
                eid,
                events_by_id[eid],
                manifest,
                max_critique,
                effective_backend,
                io_lock=io_lock,
            )
            if fa is not None:
                finals.append(fa)
                continue
            _mark_event_error(eid, last_exc)
            if _orchestrator_fail_fast() and last_exc is not None:
                raise last_exc
    elif pending_eids:
        logger.info(
            "Orchestrator parallel mode: workers=%s pending_events=%s",
            parallel_workers,
            len(pending_eids),
        )
        fail_fast_exc: BaseException | None = None
        with ThreadPoolExecutor(max_workers=parallel_workers) as pool:
            futures = {
                pool.submit(
                    _try_process_event_with_retries,
                    run_dir,
                    eid,
                    events_by_id[eid],
                    manifest,
                    max_critique,
                    effective_backend,
                    io_lock=io_lock,
                ): eid
                for eid in pending_eids
            }
            for future in as_completed(futures):
                eid = futures[future]
                fa, last_exc = future.result()
                if fa is not None:
                    finals.append(fa)
                    continue
                _mark_event_error(eid, last_exc)
                if _orchestrator_fail_fast() and last_exc is not None:
                    fail_fast_exc = last_exc
                    for pending in futures:
                        pending.cancel()
                    break
        if fail_fast_exc is not None:
            raise fail_fast_exc

    if not finals:
        _append_queue(run_dir, {"action": "merge_skipped", "reason": "no_completed_items"})
        manifest["finished_at_utc"] = _utc_now_iso()
        _save_manifest(run_dir, manifest)
        diagnostics["status_label"] = "DEGRADED"
        diagnostics["alerts"].append("merge_skipped_no_completed_items")
        diagnostics["finished_at_utc"] = _utc_now_iso()
        ORCHESTRATOR_DIAGNOSTICS_FILE.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "run_dir": str(run_dir),
            "count": 0,
            "manifest": manifest,
            "merge": "skipped",
            "status_label": diagnostics["status_label"],
            "alerts": diagnostics["alerts"],
        }

    merged = merge_news_assessments(finals, evidence)
    try:
        from digest_assessment_routing import annotate_assessments_routing  # noqa: WPS433

        na = merged.get("news_assessments")
        if isinstance(na, list) and na:
            merged["news_assessments"] = annotate_assessments_routing(na)
    except Exception:
        pass
    try:
        from digest_assessment_rules import polish_assessments_payload  # noqa: WPS433

        merged = polish_assessments_payload(merged)
    except ImportError:
        pass
    ASSESSMENTS_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    _append_queue(run_dir, {"action": "merge_done", "assessments_path": str(ASSESSMENTS_FILE)})
    manifest["finished_at_utc"] = _utc_now_iso()
    _save_manifest(run_dir, manifest)
    total_events = len(manifest.get("event_ids") or [])
    done_count = sum(1 for st in manifest.get("item_status", {}).values() if st == "done")
    diagnostics["contracts"].append({"name": "final_items_non_empty", "ok": len(finals) > 0, "details": f"count={len(finals)}"})
    diagnostics["events_done"] = done_count
    diagnostics["events_error"] = error_count
    diagnostics["events_total"] = total_events
    if error_count > 0 or done_count < total_events:
        diagnostics["status_label"] = "DEGRADED"
        diagnostics["alerts"].append(f"orchestrator_partial:{done_count}/{total_events}_done")
    else:
        diagnostics["status_label"] = "SUCCESS"
    diagnostics["finished_at_utc"] = _utc_now_iso()
    ORCHESTRATOR_DIAGNOSTICS_FILE.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "run_dir": str(run_dir),
        "count": len(finals),
        "manifest": manifest,
        "status_label": diagnostics["status_label"],
        "alerts": diagnostics["alerts"],
        "events_done": done_count,
        "events_error": error_count,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument("--resume", default=None, help="Продолжить существующий run_id каталога pipeline/")
    parser.add_argument("--max-critique-rounds", type=int, default=2, help="Максимум раундов критики на событие")
    parser.add_argument(
        "--backend",
        choices=["stub", "hermes_delegate"],
        default="stub",
        help="stub — без LLM; hermes_delegate — delegate_task + LMStudio (см. DIGEST_PIPELINE_BACKEND)",
    )
    parser.add_argument("--limit-events", type=int, default=None, help="Ограничить число событий (отладка)")
    args = parser.parse_args()

    try:
        summary = run_pipeline(
            mode=args.mode,
            resume_run_id=args.resume,
            max_critique=max(0, args.max_critique_rounds),
            limit_events=args.limit_events,
            cli_backend=args.backend,
        )
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps({"status": "ok", **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
