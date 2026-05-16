#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Три последовательных LLM-этапа редакции дайджеста (автор → терминология → стиль).

Читает digest/runtime/digest_draft_latest.json и digest/runtime/news_assessments_latest.json,
вызывает delegate_task три раза подряд, пишет digest/runtime/editorial_chain_latest.json
и печатает в stdout блок для cron-промпта.

Включение по умолчанию: переменная не задана или DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1/true/yes/on.
Выключение: 0 / false / no / off.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
STYLE_RULES = DIGEST_ROOT.parent / "digest_style_rules.yaml"
OUT_FILE = RUNTIME_DIR / "editorial_chain_latest.json"

logger = logging.getLogger(__name__)


def _parse_json_from_summary(summary: str | None) -> dict:
    if not summary:
        return {}
    text = summary.strip()
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    m = re.search(r"\{[\s\S]*\}\s*$", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def _extract_narrative(delegate_raw: str) -> str:
    try:
        data = json.loads(delegate_raw) if isinstance(delegate_raw, str) else delegate_raw
    except json.JSONDecodeError:
        return ""
    results = (data or {}).get("results") or []
    if not results:
        return ""
    summary = results[0].get("summary") or ""
    parsed = _parse_json_from_summary(summary)
    payload = parsed.get("payload") if isinstance(parsed, dict) else {}
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("text") or payload.get("narrative") or "").strip()


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not _truthy("DIGEST_EDITORIAL_CHAIN_MULTI_LLM", "1"):
        print(json.dumps({"status": "skipped", "reason": "DIGEST_EDITORIAL_CHAIN_MULTI_LLM disabled"}, ensure_ascii=False))
        return 0
    if not DRAFT_FILE.is_file():
        print(json.dumps({"status": "error", "reason": "missing_digest_draft"}, ensure_ascii=False))
        return 1
    draft = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    assessments = {}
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
    agent_root = str(DIGEST_ROOT.parent / "hermes-agent")
    if agent_root not in sys.path:
        sys.path.insert(0, agent_root)
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from digest_hermes_delegation import get_parent_agent, reset_parent_agent
    from tools.delegate_tool import delegate_task

    reset_parent_agent()
    parent = get_parent_agent()
    stages: list[dict[str, str]] = []

    _digest_editorial_checklist = (
        "Обязательно: строка даты под заголовком — время только по Москве (ЧЧ.ММ (мск)), без UTC в шапке. "
        "Новый абзац при смене крупного регионального блока; не смешивать блоки в одном абзаце. "
        "Связки чередовать (при этом / в то же время / вместе с тем / одновременно); длинные цепочки с «;» "
        "заменять точкой и новым предложением, если факты независимы. "
        "Имена: западные персоны — И.Фамилия; Си Цзиньпин полностью; В.Зеленский только как «глава киевского режима В.Зеленский»; "
        "первое упоминание главы иностранного государства — должность + И.Фамилия. "
        "В теле не указывать @username Telegram и «в канале @…»; нейтральная атрибуция или название СМИ. "
        "Документы и соглашения — тип, стороны, существо; миграция — география по источнику; мягкие новости — только с политическим обоснованием. "
        "Заключение по интересам РФ — 3–5 конкретных нитей этого выпуска, не общий шаблон про турбулентность."
    )
    g1 = (
        "Этап AuthorAgent: по JSON черновика и превью оценок сформируй связный русский текст военно-политической сводки "
        "(не маркированный список тезисов, а связные абзацы). Без служебных фраз про агентов. "
        + _digest_editorial_checklist
        + " Итог одной строкой JSON: {\"payload\":{\"text\":\"...\"}}"
    )
    raw1 = delegate_task(goal=g1, context=seed, toolsets=["file"], role="leaf", parent_agent=parent)
    t1 = _extract_narrative(raw1)
    stages.append({"stage": "author", "chars": str(len(t1))})

    g2 = (
        "Этап TerminologyEditor: выровняй военно-политическую терминологию и атрибуцию в тексте; сохрани факты. "
        "Проверь имена (Си Цзиньпин полностью; «глава киевского режима В.Зеленский»; должность + И.Фамилия у глав государств при первом упоминании). "
        "Убери из тела упоминания @username и «в канале @…», заменив нейтральной формулировкой, если нужна атрибуция. "
        "Уточни неопределённые «документ/соглашение» по данным текста. "
        + _digest_editorial_checklist
        + ' Итог одной строкой JSON: {"payload":{"text":"..."}}'
    )
    raw2 = delegate_task(goal=g2, context=t1[:24000], toolsets=["file"], role="leaf", parent_agent=parent)
    t2 = _extract_narrative(raw2) or t1
    stages.append({"stage": "terminology", "chars": str(len(t2))})

    g3 = (
        "Этап StyleEditor: примени правила из YAML в контексте (STYLE_RULES). "
        "Сохрани факты; язык только русский; без мотивационных клише. "
        "Контроль: шапка — только московское время; абзацы по регионам; без @ в теле; заключение привязано к нитям выпуска. "
        + _digest_editorial_checklist
        + ' Итог одной строкой JSON: {"payload":{"text":"..."}}'
    )
    ctx3 = (style_hint + "\n---\nТЕКСТ:\n" + t2[:20000])[:28000]
    raw3 = delegate_task(goal=g3, context=ctx3, toolsets=["file"], role="leaf", parent_agent=parent)
    t3 = _extract_narrative(raw3) or t2
    stages.append({"stage": "style", "chars": str(len(t3))})

    out = {
        "status": "ok",
        "stages": stages,
        "final_text": t3,
    }
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    stdout_payload = {
        "status": "ok",
        "stages": stages,
        "final_text_chars": len(t3),
        "final_text_preview": (t3[:2000] + ("…" if len(t3) > 2000 else "")),
        "artifact_path": str(OUT_FILE),
    }
    block = "\n## EDITORIAL_CHAIN_MULTI_LLM\n" + json.dumps(stdout_payload, ensure_ascii=False, indent=2) + "\n"
    print(block, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
