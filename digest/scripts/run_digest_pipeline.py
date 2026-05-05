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
    # Cron daily (6:30 / 18:30):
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

DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
LAST_RUN_JSON = RUNS_DIR / "last.json"

# * Бинарь Python внутри venv (cron не наследует $PATH).
VENV_PYTHON = HERMES_ROOT / "hermes-agent" / "venv" / "bin" / "python"
SYSTEM_PYTHON = Path("/usr/bin/python3")

# * Тайм-ауты на каждый шаг (sec). Weekly шире, потому что окно 168ч.
STAGE_TIMEOUTS = {
    "daily": {
        "collect": 1200,
        "multi_agent": 1800,
        "assemble": 60,
        "rescore": 600,
        "editorial": 900,
        "drain": 120,
    },
    "weekly": {
        "collect": 2400,
        "multi_agent": 3600,
        "assemble": 60,
        "rescore": 1200,
        "editorial": 1800,
        "drain": 120,
    },
}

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
        if tail:
            logger.log(f"STAGE {stage:>9} STDOUT-tail:\n{tail}")
        if proc.stderr:
            err_tail = "\n".join(proc.stderr.rstrip().splitlines()[-12:])
            logger.log(f"STAGE {stage:>9} STDERR-tail:\n{err_tail}")
        ok = (proc.returncode == 0)
        logger.log(f"STAGE {stage:>9} END    rc={proc.returncode}  elapsed_ms={elapsed}  ok={ok}")
        return {
            "stage": stage,
            "ok": ok,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed,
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


def build_email_text(draft: dict, assessments: dict, mode: str) -> tuple[str, str]:
    """Строит plain + html версии письма."""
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


def enqueue_to_outbox(msg: EmailMessage, recipient: str, subject: str, job_id: str) -> dict:
    """Пишем .eml + .meta.json напрямую в pending/."""
    OUTBOX_PENDING.mkdir(parents=True, exist_ok=True)
    rec_id = uuid.uuid4().hex[:12]
    eml_path = OUTBOX_PENDING / f"{rec_id}.eml"
    meta_path = OUTBOX_PENDING / f"{rec_id}.meta.json"
    eml_path.write_bytes(msg.as_bytes())
    meta = {
        "id": rec_id,
        "recipient": recipient,
        "subject": subject,
        "job_id": job_id,
        "enqueued_at": datetime.now(timezone.utc).isoformat(),
        "attempts": 0,
        "next_attempt_at": datetime.now(timezone.utc).isoformat(),
        "channel_pref": ["gmail"],
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": rec_id, "recipient": recipient, "size_bytes": len(msg.as_bytes())}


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
    args = parser.parse_args()
    run_multi_agent = not bool(getattr(args, "no_multi_agent_pipeline", False))

    job_id = uuid.uuid4().hex[:8]
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = RUNS_DIR / f"{ts}_{args.mode}_{job_id}.log"
    logger = TeeLogger(log_path)

    env = load_env_secrets()
    env["HERMES_DIGEST_MODE"] = args.mode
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
    }

    logger.log(f"=== START run_digest_pipeline mode={args.mode} job_id={job_id} python={py} ===")

    timeouts = STAGE_TIMEOUTS[args.mode]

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
        ma_timeout = int(os.environ.get("DIGEST_MULTI_AGENT_TIMEOUT_SEC", "") or 0) or timeouts["multi_agent"]
        r = run_stage("multi_agent", orch_argv, env, ma_timeout, logger)
        summary["stages"].append(r)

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

    # * Если хотя бы assemble не отработал и draft отсутствует — не пытаемся слать письмо.
    if not DRAFT_FILE.exists():
        logger.log("FATAL: digest_draft_latest.json отсутствует — не можем построить письмо")
        summary["status"] = "fatal_no_draft"
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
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

    # ── Stage 3b: editorial_chain (тройная LLM-редакция) ──────────────────────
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

    # ── Stage 4: build MIME + enqueue ────────────────────────────────────────
    recipients = resolve_recipients(env, args.recipients)
    logger.log(f"STAGE  mime  recipients={recipients}  dry_run={args.dry_run_email}")
    if not recipients:
        logger.log("FATAL: список получателей пуст (нет EMAIL_PRIMARY_RECIPIENT/EMAIL_HOME_ADDRESS/YANDEX_EMAIL/GMAIL_EMAIL)")
        summary["status"] = "fatal_no_recipients"
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.close()
        return 3

    enqueued = []
    for rcpt in recipients:
        msg = build_mime(env, draft, assessments, rcpt, args.mode)
        subject = msg["Subject"]
        if args.dry_run_email:
            logger.log(f"STAGE  mime  DRY-RUN built MIME size={len(msg.as_bytes())}B for {rcpt}")
            enqueued.append({"recipient": rcpt, "dry_run": True, "size_bytes": len(msg.as_bytes())})
        else:
            info = enqueue_to_outbox(msg, rcpt, subject, job_id)
            logger.log(f"STAGE  enq   id={info['id']} recipient={rcpt} size={info['size_bytes']}B")
            enqueued.append(info)
    summary["enqueued"] = enqueued

    # ── Stage 5: drain outbox (попытка отправить сразу) ──────────────────────
    if args.dry_run_email:
        logger.log("STAGE drain SKIPPED (--dry-run-email)")
    else:
        r = run_stage("drain", [py, str(SCRIPTS_DIR / "email_outbox.py"), "drain"],
                      env, timeouts["drain"], logger)
        summary["stages"].append(r)

    summary["status"] = "ok"
    summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    LAST_RUN_JSON.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.log(f"=== END run_digest_pipeline status=ok job_id={job_id} ===")
    logger.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
