#!/usr/bin/env python3
"""
run_digest_pipeline.py — единый оркестратор полного конвейера дайджеста.

Назначение
----------
* Запускает все стадии конвейера в правильном порядке:
    1. collect_sources.py        → собирает источники, скачивает и оценивает
                                   новости, пишет news_assessments_latest.json
                                   и evidence_table_latest.json одним проходом.
    2. assemble_digest.py        → digest/runtime/digest_draft_latest.json
    3. (опц.) assess_news_batched.py — повторная LLM-переоценка top-K
                                   событий, активируется флагом --with-rescore.
    4. build MIME (text + html)  → enqueue в email_outbox/pending
    5. email_outbox.py drain     → реальная попытка отправки + retry-очередь
* Поддерживает два режима: --mode daily / --mode weekly
  (передаётся в HERMES_DIGEST_MODE → resolve_run_profile() в collect_sources.py).
* Все этапы вызываются с тайм-аутами, exit-codes и summary логируется
  в digest/runtime/digest_runs/<ts>_<mode>.log + last.json.
* На каждом шаге ошибка не останавливает следующие шаги жёстко: критические
  падения (collect/assemble) дают exit_code != 0, но email-стадия пробуется
  всегда, если есть последний draft (deg-mode: лучше отправить устаревший
  дайджест, чем не отправить ничего).

Архитектурная заметка
---------------------
collect_sources.py — это ПОЛНЫЙ конвейер: source-discovery + news-fetch +
LLM/heuristic assessment + evidence_table. Он сам пишет финальный
news_assessments_latest.json. Скрипт assess_news_batched.py существует как
ОТДЕЛЬНЫЙ ре-скоринг top_items через LLM-батчи (запускается опционально через
--with-rescore). Если запускать его всегда — он перезатрёт правильные
assessments пустым массивом, потому что source_queue содержит источники, а не
новости (формат, который assess ожидает).

Использование
-------------
    # Cron daily (05:30 / 17:30):
    run_digest_pipeline.py --mode daily

    # Cron weekly (Mon 7:00):
    run_digest_pipeline.py --mode weekly

    # Локальный тест без реальной отправки писем:
    run_digest_pipeline.py --mode daily --dry-run-email

    # Получатели через CLI (override .env):
    run_digest_pipeline.py --mode daily \
        --recipients dst1@example.com,dst2@example.com

Exit codes
----------
    0 — pipeline + email enqueue + drain успешно (или drain отложил retry).
    2 — критическая ошибка в collect/assess/assemble — pipeline-data не готова.
    3 — pipeline ОК, но не удалось ни enqueue, ни отправить письмо.
"""

from __future__ import annotations

import argparse
import json
import os
import smtplib
import socket
import subprocess
import sys
import time
import uuid
import hashlib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

# * Базовые пути.
HERMES_ROOT = Path("/home/maksim/.hermes")
DIGEST_ROOT = HERMES_ROOT / "digest"
SCRIPTS_DIR = DIGEST_ROOT / "scripts"
RUNTIME_DIR = DIGEST_ROOT / "runtime"
RUNS_DIR = RUNTIME_DIR / "digest_runs"
OUTBOX_PENDING = RUNTIME_DIR / "email_outbox" / "pending"
OUTBOX_SENT = RUNTIME_DIR / "email_outbox" / "sent"
OUTBOX_FAILED = RUNTIME_DIR / "email_outbox" / "failed"

DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
EVIDENCE_FILE = RUNTIME_DIR / "evidence_table_latest.json"
EDITORIAL_CHAIN_FILE = RUNTIME_DIR / "editorial_chain_latest.json"
LLM_SELECTION_STATE_FILE = RUNTIME_DIR / "llm_selection_state.json"
LAST_RUN_JSON = RUNS_DIR / "last.json"
BASELINE_METRICS_FILE = RUNTIME_DIR / "baseline_metrics_latest.json"
BASELINE_METRICS_HISTORY_FILE = RUNTIME_DIR / "baseline_metrics_history.jsonl"

# * Бинарь Python внутри venv (cron не наследует $PATH).
VENV_PYTHON = HERMES_ROOT / "hermes-agent" / "venv" / "bin" / "python"
SYSTEM_PYTHON = Path("/usr/bin/python3")

# * Тайм-ауты на каждый шаг (sec). Weekly шире, потому что окно 168ч.
# * Стадия collect: см. resolve_collect_timeout_sec() — при больших HERMES_DIGEST_STAGE_* и
# * HERMES_LLM_SELECTION_MAX_STAGE_SEC таймаут поднимается автоматически, либо задайте DIGEST_COLLECT_TIMEOUT_SEC.
STAGE_TIMEOUTS = {
    "daily": {
        "collect": 3600,
        "multi_agent": 1800,
        "assemble": 60,
        "rescore": 600,
        "editorial": 1800,
        "drain": 120,
    },
    "weekly": {
        "collect": 4200,
        "multi_agent": 3600,
        "assemble": 60,
        "rescore": 1200,
        "editorial": 1800,
        "drain": 120,
    },
}


def _apply_full_catalog_env_to_dict(env: dict, mode: str) -> Path:
    """Подмешивает env operational-каталога (sources_operational_full.yaml) в dict для subprocess."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_collect_env import apply_collect_env  # noqa: WPS433

    profile = "weekly_full" if mode == "weekly" else "daily_full"
    sources = apply_collect_env(profile, mode=mode)
    prefixes = (
        "HERMES_DIGEST_",
        "DIGEST_COLLECT_",
        "DIGEST_PIPELINE_",
        "HERMES_RSS_",
        "HERMES_WEBSITES_",
        "HERMES_SOCIAL_",
    )
    for key, value in os.environ.items():
        if key.startswith(prefixes):
            env[key] = value
    env["HERMES_DIGEST_SOURCES_FILE"] = str(sources)
    return sources


def _float_env_stage(name: str, default: float, env: dict) -> float:
    raw = env.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def resolve_collect_timeout_sec(mode: str, env: dict) -> tuple[int, int]:
    """Возвращает (эффективный_таймаут_сек, табличный_базовый_сек) для subprocess collect_sources.

    Оценка согласована с env-бюджетами стадий в collect_sources.py и с HERMES_LLM_SELECTION_MAX_STAGE_SEC,
    чтобы внешний timeout не обрывал прогон раньше внутренних лимитов.

    DIGEST_COLLECT_TIMEOUT_SEC не может быть ниже max(таблица, автооценка), если не задан
    DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1 (для отладки).
    """
    table = int(STAGE_TIMEOUTS[mode]["collect"])
    brss = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_RSS_SEC", 120.0, env)
    bweb = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC", 300.0, env)
    btg = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC", 300.0, env)
    bsocial = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC", 900.0, env)
    bfallback = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC", 120.0, env)
    bnews = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_NEWSNOW_SEC", 30.0, env)
    bfull = _float_env_stage("HERMES_DIGEST_STAGE_BUDGET_FULLTEXT_SEC", 120.0, env)
    try:
        llm_cap = int(str(env.get("HERMES_LLM_SELECTION_MAX_STAGE_SEC") or "900").strip() or "900")
    except ValueError:
        llm_cap = 900

    sequential_io = (
        brss + bweb + btg + bsocial + max(bfallback, 60.0) + bfallback + bnews + bfallback
    )
    post_io_slack = bfull + 420.0
    estimated = int(sequential_io + post_io_slack + float(llm_cap) + 300.0)
    floor = max(table, estimated)

    explicit = str(env.get("DIGEST_COLLECT_TIMEOUT_SEC") or "").strip()
    allow_low = str(env.get("DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if explicit:
        try:
            ex = max(int(explicit), 120)
            if allow_low:
                return min(ex, 86400), table
            merged = max(floor, ex)
            if ex < floor:
                # * Логируется вызывающим кодом при необходимости
                pass
            return min(merged, 86400), table
        except ValueError:
            pass

    return min(floor, 86400), table


def _count_evidence_events_for_timeout(event_limit: int | None) -> int:
    """Число событий в evidence (для оценки длительности multi_agent)."""
    path = EVIDENCE_FILE
    if not path.is_file():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return 0
    ev = data.get("events")
    n = len(ev) if isinstance(ev, list) else 0
    if event_limit is not None and event_limit > 0:
        n = min(n, event_limit)
    return n


def resolve_multi_agent_timeout_sec(
    mode: str, env: dict, timeouts: dict, *, event_limit: int | None = None
) -> tuple[int, int]:
    """Эффективный таймаут subprocess digest_pipeline_orchestrator (multi_agent).

    Учитывает число событий в evidence_table_latest.json, DIGEST_PIPELINE_BACKEND,
    DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC и опционально DIGEST_MULTI_AGENT_TIMEOUT_SEC.

    Явный DIGEST_MULTI_AGENT_TIMEOUT_SEC не опускается ниже оценки, кроме случая
    DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1.
    """
    table = int(timeouts["multi_agent"])
    n = _count_evidence_events_for_timeout(event_limit)
    try:
        delegate_t = int(str(env.get("DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC") or "1200").strip() or "1200")
    except ValueError:
        delegate_t = 1200

    backend = (env.get("DIGEST_PIPELINE_BACKEND") or "hermes_delegate").strip().lower()
    if backend == "stub":
        estimated = 120 + n * 20
    else:
        # * До четырёх последовательных delegate_task на событие (run_event_full_cascade).
        per_evt = min(7200, int(4 * min(delegate_t, 900) + 360))
        estimated = int(n * per_evt * 1.08 + 900)

    floor = max(table, estimated)

    explicit = str(env.get("DIGEST_MULTI_AGENT_TIMEOUT_SEC") or "").strip()
    allow_low = str(env.get("DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    ex_val = 0
    if explicit:
        try:
            ex_val = max(int(explicit), 60)
        except ValueError:
            ex_val = 0

    if ex_val and allow_low:
        return min(ex_val, 86400), table
    if ex_val:
        return min(max(floor, ex_val), 86400), table
    return min(floor, 86400), table


# * Максимальное число bullets, которое включаем в тело письма.
BODY_BULLETS_LIMIT = 25


# ──────────────────────────────────────────────────────────────────────────────
# .env loader (cron не подгружает HOME/.env; читаем явно)
# ──────────────────────────────────────────────────────────────────────────────
def load_env_secrets() -> dict:
    secrets = dict(os.environ)
    env_path = HERMES_ROOT / ".env"
    if not env_path.exists():
        return secrets
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        secrets.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return secrets


# ──────────────────────────────────────────────────────────────────────────────
# Логгер: stdout + file
# ──────────────────────────────────────────────────────────────────────────────
class TeeLogger:
    """Дублирует все строки в stdout и в файл-лог."""

    def __init__(self, log_path: Path) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = log_path.open("a", encoding="utf-8")
        self.path = log_path

    def log(self, msg: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"[{ts}] {msg}"
        print(line, flush=True)
        self.fh.write(line + "\n")
        self.fh.flush()

    def close(self) -> None:
        try:
            self.fh.close()
        except Exception:  # noqa: BLE001
            pass


# ──────────────────────────────────────────────────────────────────────────────
# Subprocess helper
# ──────────────────────────────────────────────────────────────────────────────
def run_stage(
    stage: str,
    argv: list[str],
    env: dict,
    timeout_s: int,
    logger: TeeLogger,
) -> dict:
    """Запускает скрипт под subprocess и собирает summary."""
    logger.log(f"STAGE {stage:>9} START  cmd={' '.join(argv)}  timeout={timeout_s}s")
    started = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=str(DIGEST_ROOT),
        )
        elapsed = int((time.monotonic() - started) * 1000)
        # ! stdout стадии может быть большим (assess пишет JSON-summary) — пишем в лог только финальные строки.
        tail = "\n".join((proc.stdout or "").rstrip().splitlines()[-12:])
        err_tail = "\n".join((proc.stderr or "").rstrip().splitlines()[-12:])
        if tail:
            logger.log(f"STAGE {stage:>9} STDOUT-tail:\n{tail}")
        if err_tail:
            logger.log(f"STAGE {stage:>9} STDERR-tail:\n{err_tail}")
        ok = (proc.returncode == 0)
        logger.log(f"STAGE {stage:>9} END    rc={proc.returncode}  elapsed_ms={elapsed}  ok={ok}")
        return {
            "stage": stage,
            "ok": ok,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed,
            "stdout_tail": tail,
            "stderr_tail": err_tail,
        }
    except subprocess.TimeoutExpired:
        elapsed = int((time.monotonic() - started) * 1000)
        logger.log(f"STAGE {stage:>9} TIMEOUT after {timeout_s}s")
        return {
            "stage": stage,
            "ok": False,
            "returncode": -1,
            "elapsed_ms": elapsed,
            "error": "timeout",
        }
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.monotonic() - started) * 1000)
        logger.log(f"STAGE {stage:>9} EXCEPTION  {type(exc).__name__}: {exc}")
        return {
            "stage": stage,
            "ok": False,
            "returncode": -2,
            "elapsed_ms": elapsed,
            "error": f"{type(exc).__name__}: {exc}",
        }


def load_json_safe(path: Path, default: dict | list | None = None):
    if not path.exists():
        return default if default is not None else {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default if default is not None else {}


def read_evidence_metrics() -> dict:
    evidence = load_json_safe(EVIDENCE_FILE, default={}) or {}
    return {
        "events_total": int(evidence.get("events_total", 0) or 0),
        "duplicates_detected": int(evidence.get("duplicates_detected", 0) or 0),
        "semantic_duplicates_detected": int(evidence.get("semantic_duplicates_detected", 0) or 0),
        "filtered_irrelevant": int(evidence.get("filtered_irrelevant", 0) or 0),
        "filtered_out_of_window": int(evidence.get("filtered_out_of_window", 0) or 0),
    }


def read_llm_selection_metrics() -> dict:
    state = load_json_safe(LLM_SELECTION_STATE_FILE, default={}) or {}
    return {
        "status": str(state.get("status", "unknown")),
        "candidates_total": int(state.get("candidates_total", 0) or 0),
        "processed": int(state.get("processed", 0) or 0),
        "llm_errors": int(state.get("llm_errors", 0) or 0),
        "retries_total": int(state.get("retries_total", 0) or 0),
        "fallback_used": bool(state.get("fallback_used", False)),
        "selection_stage_ms": int(state.get("selection_stage_ms", 0) or 0),
        "queue_lag_sec": float(state.get("queue_lag_sec", 0.0) or 0.0),
    }


def _infer_daily_slot() -> str:
    local_now = datetime.now().astimezone()
    hour = int(local_now.hour)
    minute = int(local_now.minute)
    total_min = hour * 60 + minute
    morning_target = 4 * 60
    legacy_morning_target = 5 * 60 + 30
    evening_target = 17 * 60 + 30
    if abs(total_min - morning_target) <= 90:
        return "04:00"
    if abs(total_min - legacy_morning_target) <= 90:
        return "05:30"
    if abs(total_min - evening_target) <= 90:
        return "17:30"
    return "other"


def _stage_elapsed_ms(summary: dict, stage_name: str) -> int:
    for stage in summary.get("stages", []):
        if stage.get("stage") == stage_name:
            return int(stage.get("elapsed_ms", 0) or 0)
    return 0


def write_baseline_metrics(summary: dict) -> dict:
    slot = _infer_daily_slot() if summary.get("mode") == "daily" else "weekly"
    metrics = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "job_id": summary.get("job_id"),
        "mode": summary.get("mode"),
        "slot": slot,
        "status_label": summary.get("status_label"),
        "alerts": list(summary.get("alerts", [])),
        "timings_ms": {
            "collect": _stage_elapsed_ms(summary, "collect"),
            "multi_agent": _stage_elapsed_ms(summary, "multi_agent"),
            "assemble": _stage_elapsed_ms(summary, "assemble"),
            "editorial_chain": _stage_elapsed_ms(summary, "editorial_chain"),
            "drain": _stage_elapsed_ms(summary, "drain"),
        },
        "evidence_metrics": summary.get("evidence_metrics", {}),
        "llm_selection_metrics": summary.get("llm_selection_metrics", {}),
    }
    BASELINE_METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_METRICS_FILE.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    with BASELINE_METRICS_HISTORY_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(metrics, ensure_ascii=False) + "\n")
    return metrics


def build_fallback_digest_text(draft: dict, assessments: dict, mode: str) -> str:
    title = draft.get("title") or "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"
    pub = draft.get("publication_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    main_thesis = (draft.get("main_thesis") or "").strip()
    if not main_thesis:
        main_thesis = "Данные ограничены, поэтому оценка военно-политической динамики носит предварительный характер."
    items = (assessments or {}).get("news_assessments") or []
    facts = []
    for it in items[:8]:
        thesis = (it.get("thesis") or "").strip() if isinstance(it, dict) else ""
        if thesis:
            facts.append(thesis)
    parts = [title, f"Дата формирования: {pub}.", "", main_thesis]
    if facts:
        parts.append("")
        parts.append("Дополнительно фиксируются следующие подтвержденные факты.")
        parts.extend(facts)
    if mode == "weekly":
        rf = (draft.get("rf_conclusion") or "").strip()
        if rf:
            parts.append("")
            parts.append("Вывод по значимости для интересов Российской Федерации.")
            parts.append(rf)
    parts.append("")
    parts.append("Источник данных частично ограничен; выпуск помечен как деградированный.")
    return "\n".join(parts).strip()


def extract_editorial_text(draft: dict, assessments: dict, mode: str) -> str:
    payload = load_json_safe(EDITORIAL_CHAIN_FILE, default={}) or {}
    text = (payload.get("final_text") or "").strip() if isinstance(payload, dict) else ""
    if text:
        return text
    return build_fallback_digest_text(draft, assessments, mode)


def write_editorial_fallback(text: str, logger: TeeLogger) -> None:
    payload = load_json_safe(EDITORIAL_CHAIN_FILE, default={}) or {}
    payload["status"] = "fallback"
    payload["final_text"] = text
    payload["fallback_generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    EDITORIAL_CHAIN_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.log("editorial_fallback: constrained text written to editorial_chain_latest.json")


def run_editorial_gate(py: str, env: dict, logger: TeeLogger, mode: str) -> dict:
    text = extract_editorial_text(load_json_safe(DRAFT_FILE, default={}) or {}, load_json_safe(ASSESSMENTS_FILE, default={}) or {}, mode)
    gate_input = RUNTIME_DIR / "editorial_gate_input.txt"
    gate_input.write_text(text, encoding="utf-8")
    report_type = "weekly_monday_0630" if mode == "weekly" else "daily"
    result = run_stage(
        "editorial_gate",
        [
            py,
            str(SCRIPTS_DIR / "editorial_gate.py"),
            "--input-file",
            str(gate_input),
            "--assessments-file",
            str(ASSESSMENTS_FILE),
            "--report-type",
            report_type,
        ],
        env,
        45,
        logger,
    )
    return result


# ──────────────────────────────────────────────────────────────────────────────
# MIME builder из draft + assessments
# ──────────────────────────────────────────────────────────────────────────────
def _format_subject(draft: dict, mode: str) -> str:
    pub = draft.get("publication_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if mode == "weekly":
        return f"[Hermes] Военно-политическая сводка (неделя) — {pub}"
    return f"[Hermes] Военно-политическая сводка — {pub}"


def _enrich_bullets(assessments: dict) -> list[dict]:
    """Возвращает отсортированный по significance список bullet-ов с метаданными."""
    items = assessments.get("news_assessments", []) if isinstance(assessments, dict) else []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        thesis = (it.get("thesis") or "").strip()
        if not thesis:
            continue
        out.append({
            "thesis": thesis,
            "significance": int(it.get("significance_1_10", 0) or 0),
            "confidence": float(it.get("confidence", 0.0) or 0.0),
            "citations": [c.get("url") for c in (it.get("citations") or []) if isinstance(c, dict) and c.get("url")],
        })
    out.sort(key=lambda x: x["significance"], reverse=True)
    return out


def _editorial_final_text() -> str:
    payload = load_json_safe(EDITORIAL_CHAIN_FILE, default={}) or {}
    if not isinstance(payload, dict):
        return ""
    return (payload.get("final_text") or "").strip()


def _build_email_text_from_editorial(editorial_text: str, draft: dict, mode: str) -> tuple[str, str]:
    """Письмо из editorial_chain.final_text (редакционная сводка)."""
    pub = draft.get("publication_date") or ""
    title = draft.get("title") or "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"
    mode_label = "недельная" if mode == "weekly" else "дневная"

    plain_lines = [
        title,
        f"Дата: {pub}",
        f"Режим: {mode_label}",
        "",
        editorial_text,
        "",
        "—",
        "Автоматическая отправка Hermes pipeline.",
    ]
    plain = "\n".join(plain_lines)

    def _h(s: str) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    body_paragraphs = [p.strip() for p in editorial_text.split("\n\n") if p.strip()]
    if not body_paragraphs:
        body_paragraphs = [editorial_text.strip()] if editorial_text.strip() else [""]
    body_html = "".join(f"<p>{_h(p).replace(chr(10), '<br>')}</p>" for p in body_paragraphs)

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{_h(title)}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; color: #222; max-width: 720px; margin: auto; padding: 16px; }}
  h1 {{ font-size: 18px; margin: 0 0 4px 0; }}
  .meta {{ color: #777; font-size: 12px; margin-bottom: 12px; }}
  p {{ margin: 0 0 12px 0; line-height: 1.45; }}
  .footer {{ color: #999; font-size: 11px; margin-top: 18px; border-top: 1px solid #eee; padding-top: 8px; }}
</style></head><body>
<h1>{_h(title)}</h1>
<div class="meta">{_h(pub)} · {mode_label} сводка</div>
{body_html}
<div class="footer">Автоматическая отправка Hermes pipeline. mode={mode}</div>
</body></html>"""

    return plain, html


def _build_email_text_from_draft(draft: dict, assessments: dict, mode: str) -> tuple[str, str]:
    """Письмо из draft + news_assessments (fallback без editorial_chain)."""
    bullets = _enrich_bullets(assessments)[:BODY_BULLETS_LIMIT]
    pub = draft.get("publication_date") or ""
    title = draft.get("title") or "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"
    main_thesis = draft.get("main_thesis") or ""
    rf_conclusion = draft.get("rf_conclusion") or ""
    notes = draft.get("editorial_notes") or ""

    # ── Plain text ────────────────────────────────────────────────────────────
    plain_lines = [
        title,
        f"Дата: {pub}",
        f"Режим: {'недельная' if mode == 'weekly' else 'дневная'}",
        "",
        f"Главный тезис: {main_thesis}",
        "",
        "События периода:",
    ]
    if not bullets:
        plain_lines.append("  (нет верифицированных событий за период)")
    else:
        for b in bullets:
            cites = ""
            if b["citations"]:
                cites = f"  [источники: {', '.join(b['citations'][:3])}]"
            plain_lines.append(f"  • [significance={b['significance']:>2}, conf={b['confidence']:.2f}] {b['thesis']}{cites}")
    plain_lines += ["", f"Вывод для интересов РФ: {rf_conclusion}"]
    if notes:
        plain_lines += ["", f"Редакторские пометки: {notes}"]
    plain_lines += ["", "—", "Автоматическая отправка Hermes pipeline."]
    plain = "\n".join(plain_lines)

    # ── HTML ─────────────────────────────────────────────────────────────────
    def _h(s: str) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    bullet_html = []
    if not bullets:
        bullet_html.append("<li><i>нет верифицированных событий за период</i></li>")
    else:
        for b in bullets:
            cite_html = ""
            if b["citations"]:
                links = " ".join(
                    f'<a href="{_h(u)}">[{i + 1}]</a>' for i, u in enumerate(b["citations"][:3])
                )
                cite_html = f' <span style="color:#888">{links}</span>'
            bullet_html.append(
                f'<li><b>[{b["significance"]}/{b["confidence"]:.2f}]</b> '
                f'{_h(b["thesis"])}{cite_html}</li>'
            )

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{_h(title)}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; color: #222; max-width: 720px; margin: auto; padding: 16px; }}
  h1 {{ font-size: 18px; margin: 0 0 4px 0; }}
  .meta {{ color: #777; font-size: 12px; margin-bottom: 12px; }}
  .lead {{ background: #f6f6f6; padding: 10px 14px; border-left: 3px solid #444; margin: 12px 0; }}
  ul {{ padding-left: 20px; }}
  li {{ margin-bottom: 6px; }}
  .footer {{ color: #999; font-size: 11px; margin-top: 18px; border-top: 1px solid #eee; padding-top: 8px; }}
</style></head><body>
<h1>{_h(title)}</h1>
<div class="meta">{_h(pub)} · {('недельная' if mode == 'weekly' else 'дневная')} сводка</div>
<div class="lead"><b>Главный тезис.</b> {_h(main_thesis)}</div>
<h2 style="font-size:14px">События периода</h2>
<ul>{''.join(bullet_html)}</ul>
<div class="lead"><b>Вывод для интересов РФ.</b> {_h(rf_conclusion)}</div>
{(f'<div style="color:#a55;font-size:12px">Редакторские пометки: {_h(notes)}</div>' if notes else '')}
<div class="footer">Автоматическая отправка Hermes pipeline. mode={mode}</div>
</body></html>"""

    return plain, html


def build_email_text(draft: dict, assessments: dict, mode: str) -> tuple[str, str]:
    """Строит plain + html: editorial_chain.final_text при наличии, иначе draft."""
    final_text = _editorial_final_text()
    if final_text:
        return _build_email_text_from_editorial(final_text, draft, mode)
    return _build_email_text_from_draft(draft, assessments, mode)


def build_mime(env: dict, draft: dict, assessments: dict, recipient: str, mode: str) -> EmailMessage:
    """Production-style MIME (multipart/alternative)."""
    sender = env.get("GMAIL_EMAIL") or env.get("YANDEX_EMAIL") or "hermes-bot@localhost"
    msg = EmailMessage()
    msg["Subject"] = _format_subject(draft, mode)
    msg["From"] = f"Hermes Bot <{sender}>"
    msg["To"] = recipient
    msg["Reply-To"] = env.get("EMAIL_HOME_ADDRESS", sender)
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg["List-Unsubscribe"] = f"<mailto:{sender}?subject=unsubscribe>"
    msg["MIME-Version"] = "1.0"
    msg["X-Hermes-Mode"] = mode
    msg["X-Hermes-ReportType"] = draft.get("report_type", mode)

    plain, html = build_email_text(draft, assessments, mode)
    msg.set_content(plain, subtype="plain", charset="utf-8", cte="quoted-printable")
    msg.add_alternative(html, subtype="html")
    return msg


# ──────────────────────────────────────────────────────────────────────────────
# Email recipients & enqueue
# ──────────────────────────────────────────────────────────────────────────────
DEFAULT_DIGEST_RECIPIENT = "hramof@mail.ru"


def resolve_recipients(env: dict, override: str | None) -> list[str]:
    if override:
        return [r.strip() for r in override.split(",") if r.strip()]
    candidates: list[str] = []
    # * Порядок предпочтения. EMAIL_PRIMARY_RECIPIENT > home > почтовые ящики отправителя.
    for key in ("EMAIL_PRIMARY_RECIPIENT", "EMAIL_HOME_ADDRESS", "GMAIL_EMAIL", "YANDEX_EMAIL"):
        value = env.get(key)
        if value:
            candidates.append(value.strip())
    # ? Дедупликация с сохранением порядка.
    seen: set[str] = set()
    out = []
    for c in candidates:
        cl = c.lower()
        if cl not in seen:
            seen.add(cl)
            out.append(c)
    if not out:
        out = [DEFAULT_DIGEST_RECIPIENT]
    return out


def _compute_issue_window_key(draft: dict, mode: str) -> str:
    pub = str(draft.get("publication_date") or "").strip()
    if not pub:
        pub = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    raw = f"{mode}|{pub}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _idempotent_already_exists(idempotency_key: str, recipient: str) -> bool:
    for base in (OUTBOX_PENDING, OUTBOX_SENT, OUTBOX_FAILED):
        if not base.exists():
            continue
        for meta_path in base.glob("*.meta.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if str(meta.get("idempotency_key", "")).strip() != idempotency_key:
                continue
            if str(meta.get("recipient", "")).strip().lower() != recipient.lower():
                continue
            return True
    return False


def enqueue_to_outbox(
    msg: EmailMessage,
    recipient: str,
    subject: str,
    job_id: str,
    idempotency_key: str,
) -> dict:
    """Пишем .eml + .meta.json напрямую в pending/."""
    OUTBOX_PENDING.mkdir(parents=True, exist_ok=True)
    rec_id = uuid.uuid4().hex[:12]
    eml_path = OUTBOX_PENDING / f"{rec_id}.eml"
    meta_path = OUTBOX_PENDING / f"{rec_id}.meta.json"
    if _idempotent_already_exists(idempotency_key, recipient):
        return {"id": None, "recipient": recipient, "size_bytes": len(msg.as_bytes()), "status": "idempotent_skip"}

    eml_path.write_bytes(msg.as_bytes())
    meta = {
        "id": rec_id,
        "recipient": recipient,
        "subject": subject,
        "job_id": job_id,
        "idempotency_key": idempotency_key,
        "enqueued_at": datetime.now(timezone.utc).isoformat(),
        "attempts": 0,
        "next_attempt_at": datetime.now(timezone.utc).isoformat(),
        "channel_pref": ["gmail"],
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": rec_id, "recipient": recipient, "size_bytes": len(msg.as_bytes())}


def _env_truthy(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() not in ("0", "false", "no", "off", "")


def _contains_context_overflow(summary: dict) -> bool:
    for stage in summary.get("stages", []):
        hay = f"{stage.get('stdout_tail', '')}\n{stage.get('stderr_tail', '')}"
        if "context length exceeded" in hay.lower():
            return True
    return False


def _resolve_telegram_env(env: dict) -> tuple[str, str]:
    token = (env.get("DIGEST_TELEGRAM_BOT_TOKEN") or env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (
        env.get("DIGEST_TELEGRAM_CHAT_ID")
        or env.get("TELEGRAM_CHAT_ID")
        or env.get("TELEGRAM_USER_ID")
        or ""
    )
    return token, str(chat_id).strip()


def _build_incident_telegram_text(summary: dict, mode: str) -> str:
    parts = [
        "Инцидент при формировании дайджеста.",
        f"Режим: {mode}.",
        "Причина: превышен лимит контекста модели (context length exceeded).",
        "Запуск помечен как деградированный; подробный текст выпуска не отправлен автоматически.",
    ]
    log_file = summary.get("log_file")
    if log_file:
        parts.append(f"Лог прогона: {log_file}")
    return "\n".join(parts)


# ──────────────────────────────────────────────────────────────────────────────
# Main orchestration
# ──────────────────────────────────────────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], required=True)
    parser.add_argument("--dry-run-email", action="store_true",
                        help="Собрать MIME, но не enqueue/drain (для smoke-тестов)")
    parser.add_argument("--skip-collect", action="store_true",
                        help="Пропустить collect_sources (использовать имеющийся news_assessments)")
    parser.add_argument("--with-rescore", action="store_true",
                        help="Запустить assess_news_batched.py поверх news_assessments "
                             "(LLM-переоценка батчами; по умолчанию ВЫКЛЮЧЕНО, т.к. "
                             "затирает корректный output collect_sources)")
    parser.add_argument("--recipients", default=None,
                        help="Comma-separated, override EMAIL_*_RECIPIENT из .env")
    parser.add_argument("--python", default=str(VENV_PYTHON if VENV_PYTHON.exists() else SYSTEM_PYTHON),
                        help="Python interpreter для подзадач")
    parser.add_argument(
        "--no-multi-agent-pipeline",
        action="store_true",
        help="Пропустить digest_pipeline_orchestrator после collect (старое поведение). По умолчанию оркестратор запускается.",
    )
    parser.add_argument(
        "--multi-agent-resume",
        default=None,
        help="Передать --resume RUN_ID в оркестратор (игнорируется вместе с --no-multi-agent-pipeline)",
    )
    parser.add_argument(
        "--max-critique-rounds",
        type=int,
        default=2,
        help="Аргумент оркестратора: раунды критики на событие (по умолчанию 2)",
    )
    parser.add_argument(
        "--digest-pipeline-backend",
        choices=["stub", "hermes_delegate"],
        default=None,
        help="Проброс в оркестратор: --backend (и DIGEST_PIPELINE_BACKEND при subprocess)",
    )
    parser.add_argument(
        "--multi-agent-limit-events",
        type=int,
        default=None,
        help="Ограничить число событий в оркестраторе (--limit-events)",
    )
    parser.add_argument(
        "--rules-diagnostics",
        action="store_true",
        help="После editorial_gate записать digest/runtime/rules_diagnostics_*.json",
    )
    args = parser.parse_args()
    run_multi_agent = not bool(getattr(args, "no_multi_agent_pipeline", False))

    job_id = uuid.uuid4().hex[:8]
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = RUNS_DIR / f"{ts}_{args.mode}_{job_id}.log"
    logger = TeeLogger(log_path)

    env = load_env_secrets()
    env["HERMES_DIGEST_MODE"] = args.mode
    sources_path = _apply_full_catalog_env_to_dict(env, args.mode)
    if run_multi_agent:
        env["HERMES_DIGEST_MULTI_AGENT"] = "1"
        if args.digest_pipeline_backend:
            env["DIGEST_PIPELINE_BACKEND"] = args.digest_pipeline_backend
    # ! venv не наследует $PATH из cron — добавим явно.
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")

    py = args.python
    summary = {
        "job_id": job_id,
        "mode": args.mode,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "log_file": str(log_path),
        "stages": [],
        "status_label": "SUCCESS",
        "alerts": [],
        "contracts": [],
    }

    logger.log(
        f"=== START run_digest_pipeline mode={args.mode} job_id={job_id} python={py} "
        f"sources={sources_path} ==="
    )

    timeouts = dict(STAGE_TIMEOUTS[args.mode])
    collect_timeout, collect_table = resolve_collect_timeout_sec(args.mode, env)
    raw_collect = str(env.get("DIGEST_COLLECT_TIMEOUT_SEC") or "").strip()
    if collect_timeout != collect_table:
        logger.log(
            f"collect timeout raised: effective={collect_timeout}s (table baseline={collect_table}s; "
            "см. HERMES_DIGEST_STAGE_BUDGET_* / HERMES_LLM_SELECTION_MAX_STAGE_SEC / DIGEST_COLLECT_TIMEOUT_SEC)"
        )
    elif raw_collect:
        try:
            want_c = max(int(raw_collect), 120)
            allow_c = str(env.get("DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE") or "").strip().lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
            if not allow_c and collect_timeout > want_c:
                logger.log(
                    f"collect timeout: DIGEST_COLLECT_TIMEOUT_SEC={want_c}s расширен до effective={collect_timeout}s "
                    "(не ниже автооценки; для принудительно короткого значения задайте DIGEST_COLLECT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1)"
                )
        except ValueError:
            pass
    timeouts["collect"] = collect_timeout

    # ── Stage 0: governance registry (agents + requirements) ──────────────────
    r = run_stage("governance", [py, str(SCRIPTS_DIR / "build_digest_governance.py")], env, 60, logger)
    summary["stages"].append(r)

    # ── Stage 1: collect_sources (full pipeline: fetch + assess + evidence) ──
    if args.skip_collect:
        logger.log("STAGE collect SKIPPED (--skip-collect)")
        summary["stages"].append({"stage": "collect", "skipped": True})
    else:
        r = run_stage("collect", [py, str(SCRIPTS_DIR / "collect_sources.py")],
                      env, timeouts["collect"], logger)
        summary["stages"].append(r)
        if not r.get("ok"):
            summary["status_label"] = "DEGRADED"
            summary["alerts"].append("collect_failed")

    # ── Stage 1b: мультиагентный конвейер по evidence (по умолчанию включён) ───
    if run_multi_agent:
        orch_argv = [
            py,
            str(SCRIPTS_DIR / "digest_pipeline_orchestrator.py"),
            "--mode",
            args.mode,
            "--max-critique-rounds",
            str(args.max_critique_rounds),
        ]
        if args.multi_agent_resume:
            orch_argv.extend(["--resume", args.multi_agent_resume])
        if args.multi_agent_limit_events is not None:
            orch_argv.extend(["--limit-events", str(args.multi_agent_limit_events)])
        if args.digest_pipeline_backend:
            orch_argv.extend(["--backend", args.digest_pipeline_backend])
        ma_timeout, ma_table = resolve_multi_agent_timeout_sec(
            args.mode, env, timeouts, event_limit=args.multi_agent_limit_events
        )
        timeouts["multi_agent"] = ma_timeout
        if ma_timeout != ma_table:
            logger.log(
                f"multi_agent timeout raised: effective={ma_timeout}s (table baseline={ma_table}s; "
                "см. evidence events_total, DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC, DIGEST_MULTI_AGENT_TIMEOUT_SEC)"
            )
        raw_ma = str(env.get("DIGEST_MULTI_AGENT_TIMEOUT_SEC") or "").strip()
        if raw_ma:
            try:
                want_m = max(int(raw_ma), 60)
                allow_m = str(env.get("DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE") or "").strip().lower() in (
                    "1",
                    "true",
                    "yes",
                    "on",
                )
                if not allow_m and ma_timeout > want_m:
                    logger.log(
                        f"multi_agent timeout: DIGEST_MULTI_AGENT_TIMEOUT_SEC={want_m}s расширен до effective={ma_timeout}s "
                        "(не ниже оценки по числу событий; короткий лимит — DIGEST_MULTI_AGENT_TIMEOUT_ALLOW_BELOW_ESTIMATE=1)"
                    )
            except ValueError:
                pass
        r = run_stage("multi_agent", orch_argv, env, ma_timeout, logger)
        summary["stages"].append(r)
        if not r.get("ok"):
            summary["status_label"] = "DEGRADED"
            summary["alerts"].append("multi_agent_failed")

    # ── Stage 2 (optional): assess_news_batched — LLM ре-скоринг ─────────────
    # ! По умолчанию выключено: collect_sources уже сам пишет news_assessments,
    # ! а assess_news_batched ожидает в queue новости (там источники) и затирает
    # ! корректный output пустым. Включается флагом --with-rescore, и тогда
    # ! читает существующий news_assessments_latest.json как input.
    if args.with_rescore:
        r = run_stage("rescore",
                      [py, str(SCRIPTS_DIR / "assess_news_batched.py"),
                       "--input", str(ASSESSMENTS_FILE)],
                      env, timeouts["rescore"], logger)
        summary["stages"].append(r)

    # ── Stage 3: assemble_digest ─────────────────────────────────────────────
    r = run_stage("assemble", [py, str(SCRIPTS_DIR / "assemble_digest.py")],
                  env, timeouts["assemble"], logger)
    summary["stages"].append(r)
    if not r.get("ok"):
        summary["status_label"] = "FAILED"
        summary["alerts"].append("assemble_failed")

    evidence_metrics = read_evidence_metrics()
    summary["evidence_metrics"] = evidence_metrics
    llm_selection_metrics = read_llm_selection_metrics()
    summary["llm_selection_metrics"] = llm_selection_metrics
    if llm_selection_metrics.get("fallback_used"):
        summary["status_label"] = "DEGRADED" if summary["status_label"] != "FAILED" else "FAILED"
        summary["alerts"].append("llm_selection_fallback_used")
    if llm_selection_metrics.get("llm_errors", 0) > 0:
        summary["alerts"].append("llm_selection_errors_present")
    summary["contracts"].append(
        {
            "name": "llm_selection_processed",
            "ok": int(llm_selection_metrics.get("processed", 0) or 0) > 0 or int(llm_selection_metrics.get("candidates_total", 0) or 0) == 0,
            "details": (
                f"processed={llm_selection_metrics.get('processed', 0)} "
                f"candidates_total={llm_selection_metrics.get('candidates_total', 0)} "
                f"status={llm_selection_metrics.get('status')}"
            ),
        }
    )
    if evidence_metrics["events_total"] <= 0:
        summary["status_label"] = "DEGRADED" if summary["status_label"] != "FAILED" else "FAILED"
        summary["alerts"].append("events_total_zero")
        summary["contracts"].append(
            {
                "name": "events_total_positive",
                "ok": False,
                "details": "events_total=0; будет использован fallback-текст",
            }
        )
    else:
        summary["contracts"].append({"name": "events_total_positive", "ok": True, "details": f"events_total={evidence_metrics['events_total']}"})
    summary["baseline_metrics"] = write_baseline_metrics(summary)

    # * Если хотя бы assemble не отработал и draft отсутствует — не пытаемся слать письмо.
    if not DRAFT_FILE.exists():
        logger.log("FATAL: digest_draft_latest.json отсутствует — не можем построить письмо")
        summary["status"] = "fatal_no_draft"
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        summary["baseline_metrics"] = write_baseline_metrics(summary)
        LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.close()
        return 2

    try:
        draft = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.log(f"FATAL: digest_draft_latest.json не парсится: {exc}")
        summary["status"] = "fatal_bad_draft"
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        summary["baseline_metrics"] = write_baseline_metrics(summary)
        LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.close()
        return 2

    assessments = {}
    if ASSESSMENTS_FILE.exists():
        try:
            assessments = json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.log(f"WARN: news_assessments_latest.json не парсится: {exc}")

    # ── Stage 3a: digest_assembly_cascade (digestAssemblerAgent + editor/critic/analyst) ─
    assembly_env = os.environ.get("DIGEST_ASSEMBLY_CASCADE", "").strip().lower()
    run_assembly = assembly_env not in ("0", "false", "no", "off")
    if not assembly_env:
        run_assembly = str(env.get("DIGEST_PIPELINE_BACKEND") or "hermes_delegate").strip().lower() == "hermes_delegate"
    if run_assembly:
        r_asm = run_stage(
            "digest_assembly_cascade",
            [py, str(SCRIPTS_DIR / "digest_assembly_cascade.py"), "--mode", args.mode],
            env,
            int(env.get("DIGEST_ASSEMBLY_CASCADE_TIMEOUT_SEC") or timeouts.get("editorial", 3600)),
            logger,
        )
        summary["stages"].append(r_asm)
        if not r_asm.get("ok"):
            summary["status_label"] = "DEGRADED"
            summary["alerts"].append("digest_assembly_cascade_failed")

    # ── Stage 3b: editorial_chain (terminology + style на тексте assembler) ───
    editorial_env_flag = os.environ.get("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1").strip().lower()
    if editorial_env_flag not in ("0", "false", "no", "off"):
        r = run_stage(
            "editorial_chain",
            [py, str(SCRIPTS_DIR / "editorial_chain.py")],
            env,
            timeouts["editorial"],
            logger,
        )
        summary["stages"].append(r)
        if not r.get("ok"):
            summary["status_label"] = "DEGRADED"
            summary["alerts"].append("editorial_chain_failed")

    gate_result = run_editorial_gate(py, env, logger, args.mode)
    summary["stages"].append(gate_result)
    if getattr(args, "rules_diagnostics", False):
        diag_path = RUNTIME_DIR / f"rules_diagnostics_{ts}.json"
        blocks_path = RUNTIME_DIR / "digest_blocks_latest.json"
        r_diag = run_stage(
            "rules_diagnostics",
            [
                py,
                str(SCRIPTS_DIR / "digest_rules_diagnostics.py"),
                "--stage",
                "all",
                "--assessments",
                str(RUNTIME_DIR / "news_assessments_latest.json"),
                "--blocks",
                str(blocks_path),
                "--output",
                str(diag_path),
            ],
            env,
            60,
            logger,
        )
        summary["stages"].append(r_diag)
        if diag_path.is_file():
            summary["rules_diagnostics_ref"] = str(diag_path)
        # * Diagnostics must not degrade pipeline status (observability only).
        if not r_diag.get("ok"):
            summary["alerts"].append("rules_diagnostics_nonzero_exit")

    _diag_env = os.environ.get("DIGEST_RULES_DIAGNOSTICS", "0").strip().lower()
    if _diag_env in ("1", "true", "yes", "on") or getattr(args, "rules_diagnostics", False):
        rollout_out = RUNTIME_DIR / "quality_rollout_latest.json"
        r_rollout = run_stage(
            "quality_rollout_report",
            [
                py,
                str(SCRIPTS_DIR / "quality_rollout_report.py"),
                "--assessments",
                str(RUNTIME_DIR / "news_assessments_latest.json"),
                "--blocks",
                str(RUNTIME_DIR / "digest_blocks_latest.json"),
                "--output",
                str(rollout_out),
            ],
            env,
            90,
            logger,
        )
        summary["stages"].append(r_rollout)
        if rollout_out.is_file():
            summary["quality_rollout_ref"] = str(rollout_out)

    if not gate_result.get("ok"):
        summary["status_label"] = "DEGRADED"
        summary["alerts"].append("editorial_gate_blocked")
        fallback_text = build_fallback_digest_text(draft, assessments, args.mode)
        write_editorial_fallback(fallback_text, logger)

    # ── Stage 3c: final_redactor (локальная финальная вычитка на Vikhr) ──────
    # * Независимый локальный проход поверх editorial/draft. Не критичен: при
    # * ошибке публикуется штатный текст. Включается env-флагом и config.enabled.
    final_redactor_flag = os.environ.get("DIGEST_FINAL_REDACTOR", "1").strip().lower()
    if final_redactor_flag not in ("0", "false", "no", "off"):
        r_red = run_stage(
            "final_redactor",
            [py, str(SCRIPTS_DIR / "final_redactor.py"), "--mode", args.mode],
            env,
            int(env.get("DIGEST_FINAL_REDACTOR_TIMEOUT_SEC") or 600),
            logger,
        )
        summary["stages"].append(r_red)
        if not r_red.get("ok"):
            summary["alerts"].append("final_redactor_failed")

    # ── Stage 4: telegram bundle + delivery (основной канал) ─────────────────
    tg_token, tg_chat = _resolve_telegram_env(env)
    telegram_sent_ok = False
    telegram_failed = False
    if tg_token and tg_chat and not args.dry_run_email:
        bundle_stage = run_stage(
            "telegram_bundle",
            [py, str(SCRIPTS_DIR / "digest_telegram_bundle.py")],
            env,
            45,
            logger,
        )
        summary["stages"].append(bundle_stage)
        if bundle_stage.get("ok"):
            text_file = str(RUNTIME_DIR / "telegram_digest_text.txt")
            sources_file = str(RUNTIME_DIR / "telegram_digest_sources.txt")
            meta_file = str(RUNTIME_DIR / "telegram_digest_meta.txt")
            # * Возвращаем штатную отправку из трёх сообщений на выпуск.
            send_targets = [
                ("telegram_send_text", text_file, f"{job_id}:text"),
                ("telegram_send_sources", sources_file, f"{job_id}:sources"),
                ("telegram_send_meta", meta_file, f"{job_id}:meta"),
            ]

            for stage_name, file_path, idem_key in send_targets:
                if not Path(file_path).exists():
                    summary["alerts"].append(f"{stage_name}_missing_file")
                    summary["status_label"] = "DEGRADED"
                    telegram_failed = True
                    continue
                send_stage = run_stage(
                    stage_name,
                    [
                        py,
                        str(SCRIPTS_DIR / "digest_telegram_send.py"),
                        "--file",
                        file_path,
                        "--idempotency-key",
                        idem_key,
                        "--retries",
                        "3",
                        "--retry-backoff-sec",
                        "2.5",
                    ],
                    env,
                    90,
                    logger,
                )
                summary["stages"].append(send_stage)
                if not send_stage.get("ok"):
                    summary["status_label"] = "DEGRADED"
                    summary["alerts"].append(f"{stage_name}_failed")
                    telegram_failed = True
            if not telegram_failed:
                telegram_sent_ok = True
        else:
            summary["status_label"] = "DEGRADED"
            summary["alerts"].append("telegram_bundle_failed")
            telegram_failed = True
    else:
        logger.log("STAGE telegram SKIPPED (token/chat absent or dry-run); e-mail fallback policy will be used")
        telegram_failed = True

    if _contains_context_overflow(summary) and tg_token and tg_chat and not args.dry_run_email:
        incident_file = RUNTIME_DIR / "telegram_digest_incident.txt"
        incident_file.write_text(_build_incident_telegram_text(summary, args.mode), encoding="utf-8")
        incident_stage = run_stage(
            "telegram_send_incident",
            [
                py,
                str(SCRIPTS_DIR / "digest_telegram_send.py"),
                "--file",
                str(incident_file),
                "--idempotency-key",
                f"{job_id}:incident",
                "--retries",
                "3",
                "--retry-backoff-sec",
                "2.5",
            ],
            env,
            90,
            logger,
        )
        summary["stages"].append(incident_stage)
        summary["alerts"].append("context_overflow_incident_notified")
        telegram_sent_ok = bool(incident_stage.get("ok"))

    # ── Stage 5: build MIME + enqueue (fallback-only) ────────────────────────
    fallback_only = _env_truthy(env.get("DIGEST_EMAIL_FALLBACK_ONLY"), default=True)
    should_send_email = (not fallback_only) or (not telegram_sent_ok) or summary["status_label"] == "FAILED"
    recipients = resolve_recipients(env, args.recipients)
    if fallback_only and recipients:
        recipients = recipients[:1]
    logger.log(
        f"STAGE  mime  recipients={recipients}  dry_run={args.dry_run_email} "
        f"fallback_only={fallback_only} should_send={should_send_email}"
    )
    if not should_send_email:
        summary["alerts"].append("email_skipped_policy_telegram_primary_ok")
        summary["enqueued"] = []
    elif not recipients:
        logger.log("FATAL: список получателей пуст (нет EMAIL_PRIMARY_RECIPIENT/EMAIL_HOME_ADDRESS/YANDEX_EMAIL/GMAIL_EMAIL)")
        summary["status"] = "fatal_no_recipients"
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        summary["baseline_metrics"] = write_baseline_metrics(summary)
        LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.close()
        return 3
    else:
        issue_key = _compute_issue_window_key(draft, args.mode)
        enqueued = []
        for rcpt in recipients:
            msg = build_mime(env, draft, assessments, rcpt, args.mode)
            subject = msg["Subject"]
            idem_key = f"digest:{issue_key}:{rcpt.lower()}"
            if args.dry_run_email:
                logger.log(f"STAGE  mime  DRY-RUN built MIME size={len(msg.as_bytes())}B for {rcpt}")
                enqueued.append({"recipient": rcpt, "dry_run": True, "size_bytes": len(msg.as_bytes())})
            else:
                info = enqueue_to_outbox(msg, rcpt, subject, job_id, idem_key)
                if info.get("status") == "idempotent_skip":
                    logger.log(f"STAGE  enq   SKIP idempotent recipient={rcpt} key={idem_key}")
                else:
                    logger.log(f"STAGE  enq   id={info['id']} recipient={rcpt} size={info['size_bytes']}B")
                enqueued.append(info)
        summary["enqueued"] = enqueued

        # ── Stage 6: drain outbox (попытка отправить сразу) ──────────────────
        if args.dry_run_email:
            logger.log("STAGE drain SKIPPED (--dry-run-email)")
        else:
            r = run_stage("drain", [py, str(SCRIPTS_DIR / "email_outbox.py"), "drain"], env, timeouts["drain"], logger)
            summary["stages"].append(r)
            if not r.get("ok"):
                summary["status_label"] = "DEGRADED"
                summary["alerts"].append("email_drain_failed")

    summary["status"] = "ok" if summary["status_label"] != "FAILED" else "error"
    summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    summary["baseline_metrics"] = write_baseline_metrics(summary)
    LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    alerts_log = RUNS_DIR / "alerts.jsonl"
    if summary.get("alerts"):
        with alerts_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"job_id": job_id, "mode": args.mode, "alerts": summary["alerts"], "status_label": summary["status_label"], "ts_utc": summary["finished_at_utc"]}, ensure_ascii=False) + "\n")
    logger.log(f"=== END run_digest_pipeline status={summary['status']} health={summary['status_label']} job_id={job_id} ===")
    logger.close()
    if summary["status_label"] == "FAILED":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
