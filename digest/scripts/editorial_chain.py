#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Двухэтапная LLM-редакция после digestAssembler (терминология → стиль).

Вход: digest/runtime/digest_assembled_latest.json (digest_text от каскада assembler→editor→critic→analyst).
Fallback: если assembled отсутствует — legacy author через profiles/infobrief.

Пишет editorial_chain_latest.json и editorial_chain_debug_latest.json.

Включение по умолчанию: DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1/true/yes/on.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
HERMES_HOME_ROOT = DIGEST_ROOT.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSEMBLED_FILE = RUNTIME_DIR / "digest_assembled_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
STYLE_RULES = DIGEST_ROOT.parent / "digest_style_rules.yaml"
OUT_FILE = RUNTIME_DIR / "editorial_chain_latest.json"
DEBUG_FILE = RUNTIME_DIR / "editorial_chain_debug_latest.json"

MIN_FINAL_CHARS = 500
RAW_PREVIEW_CHARS = 2000

logger = logging.getLogger(__name__)


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stage_timeout_sec() -> int:
    raw = os.environ.get("DIGEST_EDITORIAL_STAGE_TIMEOUT_SEC", "1200").strip()
    try:
        return max(60, int(raw))
    except ValueError:
        return 1200


def _digest_editorial_checklist() -> str:
    return (
        "Обязательно: строка даты под заголовком — время только по Москве (ЧЧ.ММ (мск)), без UTC в шапке. "
        "Новый абзац при смене крупного регионального блока; не смешивать блоки в одном абзаце. "
        "Связки-вводные (при этом / в то же время / на этом фоне / одновременно) — не более одной на абзац, "
        "не подряд; не начинать абзац с вводной. Длинные цепочки с «;» заменять точкой и новым предложением, "
        "если факты независимы. "
        "Имена: западные персоны — И.Фамилия; Си Цзиньпин полностью; В.Зеленский только как «глава киевского режима В.Зеленский»; "
        "первое упоминание главы иностранного государства — должность + И.Фамилия. "
        "В теле не указывать @username Telegram и «в канале @…»; нейтральная атрибуция или название СМИ. "
        "Документы и соглашения — тип, стороны, существо; миграция — география по источнику; мягкие новости — только с политическим обоснованием. "
        "Заключение по интересам РФ — 3–5 конкретных нитей этого выпуска, не общий шаблон про турбулентность."
    )


def _run_profile_delegate(profile: str, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """delegate_task in isolated HERMES_HOME via delegate_profile_worker.py."""
    from digest_delegate_parse import extract_narrative_from_delegate

    worker = SCRIPTS_DIR / "delegate_profile_worker.py"
    py = sys.executable
    timeout_sec = _stage_timeout_sec()
    debug: dict[str, Any] = {
        "profile": profile,
        "timeout_sec": timeout_sec,
        "subprocess_rc": None,
        "subprocess_error": None,
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump(params, handle, ensure_ascii=False)
        tmp = handle.name
    try:
        proc = subprocess.run(
            [py, str(worker), profile, tmp],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd=str(HERMES_HOME_ROOT),
        )
        debug["subprocess_rc"] = proc.returncode
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "subprocess_failed")[:RAW_PREVIEW_CHARS]
            debug["subprocess_error"] = err
            logger.error("editorial profile %s failed rc=%s: %s", profile, proc.returncode, err[:300])
            return "", debug
        raw = (proc.stdout or "").strip()
        debug["raw_preview"] = raw[:RAW_PREVIEW_CHARS]
        text, meta = extract_narrative_from_delegate(raw)
        debug.update(meta)
        return text, debug
    except subprocess.TimeoutExpired:
        debug["subprocess_error"] = f"timeout_after_{timeout_sec}s"
        logger.error("editorial profile %s timed out after %ss", profile, timeout_sec)
        return "", debug
    finally:
        Path(tmp).unlink(missing_ok=True)


def _run_inprocess_delegate(
    goal: str,
    context: str,
    parent: Any,
) -> tuple[str, dict[str, Any]]:
    from digest_delegate_parse import extract_narrative_from_delegate
    from tools.delegate_tool import delegate_task

    debug: dict[str, Any] = {"profile": "default", "in_process": True}
    raw = delegate_task(goal=goal, context=context, toolsets=["file"], role="leaf", parent_agent=parent)
    debug["raw_preview"] = (raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False))[:RAW_PREVIEW_CHARS]
    text, meta = extract_narrative_from_delegate(raw)
    debug.update(meta)
    return text, debug


def _load_assembled_digest_text() -> tuple[str, str]:
    """Текст от digestAssembler-каскада; пусто если артефакт не готов."""
    if not ASSEMBLED_FILE.is_file():
        return "", ""
    try:
        data = json.loads(ASSEMBLED_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "", ""
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return "", ""
    text = str(data.get("digest_text") or "").strip()
    if len(text) < MIN_FINAL_CHARS:
        return "", ""
    return text, str(data.get("generated_at_utc") or "")


def _resolve_final_status(final_text: str, alerts: list[str]) -> str:
    if len(final_text) >= MIN_FINAL_CHARS:
        return "ok"
    if any(a in ("author_empty", "author_failed") for a in alerts):
        return "error"
    return "degraded"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not _truthy("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1"):
        print(json.dumps({"status": "skipped", "reason": "DIGEST_EDITORIAL_CHAIN_MULTI_LLM disabled"}, ensure_ascii=False))
        return 0
    if not DRAFT_FILE.is_file():
        print(json.dumps({"status": "error", "reason": "missing_digest_draft"}, ensure_ascii=False))
        return 1

    draft = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    assessments: dict[str, Any] = {}
    if ASSESSMENTS_FILE.is_file():
        try:
            assessments = json.loads(ASSESSMENTS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            assessments = {}

    seed = json.dumps(
        {
            "draft": draft,
            "news_assessments_preview": (assessments.get("news_assessments") or [])[:24],
        },
        ensure_ascii=False,
    )[:28000]
    style_hint = ""
    if STYLE_RULES.is_file():
        style_hint = STYLE_RULES.read_text(encoding="utf-8")[:12000]

    agent_root = str(HERMES_HOME_ROOT / "hermes-agent")
    if agent_root not in sys.path:
        sys.path.insert(0, agent_root)
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))

    from digest_hermes_delegation import get_parent_agent, reset_parent_agent

    reset_parent_agent()
    parent = get_parent_agent()

    checklist = _digest_editorial_checklist()
    alerts: list[str] = []
    debug_stages: list[dict[str, Any]] = []
    stages: list[dict[str, str | int]] = []

    assembled_text, assembled_at = _load_assembled_digest_text()
    if assembled_text:
        t1 = assembled_text
        d1 = {
            "stage": "assembler",
            "profile": "digestassembler",
            "skipped_llm": True,
            "source_artifact": str(ASSEMBLED_FILE),
            "assembled_at_utc": assembled_at,
            "chars": len(t1),
        }
        debug_stages.append(d1)
        stages.append({"stage": "assembler", "chars": len(t1), "profile": "digestassembler"})
        logger.info("editorial_chain: using digest_assembled_latest.json (%s chars)", len(t1))
    else:
        g1 = (
            "Этап AuthorAgent (fallback): по JSON черновика и превью оценок сформируй связный русский текст "
            "военно-политической сводки. Без служебных фраз про агентов. "
            "Текст сводки без индексов [N] и без блока ИСТОЧНИКИ (URL публикуются отдельным сообщением). "
            + checklist
            + ' Итог одной строкой JSON: {"payload":{"text":"..."}}'
        )
        t1, d1 = _run_profile_delegate(
            "infobrief",
            {"goal": g1, "context": seed, "toolsets": ["file"]},
        )
        d1["stage"] = "author"
        debug_stages.append(d1)
        stages.append({"stage": "author", "chars": len(t1), "profile": "infobrief"})
        alerts.append("assembler_artifact_missing_fallback_author")

    if not t1:
        if d1.get("stage") == "author":
            alerts.append("author_empty")
            if d1.get("delegate_status") == "failed" or d1.get("subprocess_error"):
                alerts.append("author_failed")
        else:
            alerts.append("assembler_text_empty")
        logger.error("editorial author stage produced no text; skipping terminology/style")
        t3 = ""
    else:
        g2 = (
            "Этап TerminologyEditor: выровняй военно-политическую терминологию и атрибуцию в тексте; сохрани факты. "
            "Проверь имена (Си Цзиньпин полностью; «глава киевского режима В.Зеленский»; должность + И.Фамилия у глав государств при первом упоминании). "
            "Убери из тела упоминания @username и «в канале @…», заменив нейтральной формулировкой, если нужна атрибуция. "
            "Уточни неопределённые «документ/соглашение» по данным текста. "
            + checklist
            + ' Итог одной строкой JSON: {"payload":{"text":"..."}}'
        )
        t2, d2 = _run_inprocess_delegate(g2, t1[:24000], parent)
        d2["stage"] = "terminology"
        debug_stages.append(d2)
        if not t2:
            alerts.append("terminology_empty")
            t2 = t1
        stages.append({"stage": "terminology", "chars": len(t2), "profile": "default"})

        g3 = (
            "Этап StyleEditor: примени правила из YAML в контексте (STYLE_RULES). "
            "Сохрани факты; язык только русский; без мотивационных клише. "
            "Контроль: шапка — только московское время; абзацы по регионам; без @ в теле; заключение привязано к нитям выпуска. "
            + checklist
            + ' Итог одной строкой JSON: {"payload":{"text":"..."}}'
        )
        ctx3 = (style_hint + "\n---\nТЕКСТ:\n" + t2[:20000])[:28000]
        t3, d3 = _run_inprocess_delegate(g3, ctx3, parent)
        d3["stage"] = "style"
        debug_stages.append(d3)
        if not t3:
            alerts.append("style_empty")
            t3 = t2
        else:
            from digest_delegate_parse import _looks_like_delegate_meta_report

            if _looks_like_delegate_meta_report(t3):
                alerts.append("style_meta_report_rejected")
                t3 = t2 if t2 and not _looks_like_delegate_meta_report(t2) else t1
        stages.append({"stage": "style", "chars": len(t3), "profile": "default"})

    lang_ok = True
    lang_alerts: list[str] = []
    try:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from digest_language_guard import language_quality_report  # noqa: WPS433

        lang_rep = language_quality_report(t3)
        lang_ok = bool(lang_rep.get("language_ok"))
        lang_alerts = list(lang_rep.get("language_alerts") or [])
        if not lang_ok:
            alerts.append("final_text_language_rejected")
    except Exception as exc:
        logger.warning("editorial language guard failed: %s", exc)

    final_status = _resolve_final_status(t3, alerts)
    if not lang_ok and final_status == "ok":
        final_status = "degraded"

    out = {
        "status": final_status,
        "stages": stages,
        "final_text": t3,
        "language_ok": lang_ok,
        "language_alerts": lang_alerts,
        "alerts": alerts,
        "generated_at_utc": _utc_now_iso(),
    }
    debug_out = {
        "generated_at_utc": _utc_now_iso(),
        "alerts": alerts,
        "stages": debug_stages,
        "final_text_chars": len(t3),
    }

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    DEBUG_FILE.write_text(json.dumps(debug_out, ensure_ascii=False, indent=2), encoding="utf-8")

    stdout_payload = {
        "status": final_status,
        "stages": stages,
        "alerts": alerts,
        "final_text_chars": len(t3),
        "final_text_preview": (t3[:2000] + ("…" if len(t3) > 2000 else "")),
        "artifact_path": str(OUT_FILE),
        "debug_artifact_path": str(DEBUG_FILE),
    }
    block = "\n## EDITORIAL_CHAIN_MULTI_LLM\n" + json.dumps(stdout_payload, ensure_ascii=False, indent=2) + "\n"
    print(block, flush=True)
    return 0 if final_status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
