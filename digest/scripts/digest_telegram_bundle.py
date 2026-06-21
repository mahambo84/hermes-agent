#!/usr/bin/env python3
"""
Формирует три текстовых файла для Telegram по результатам дайджеста.

Назначение
----------
Скрипт читает артефакты пайплайна:
- digest/runtime/digest_draft_latest.json
- digest/runtime/news_assessments_latest.json
- (опционально) digest/runtime/editorial_chain_latest.json
- (опционально) digest/runtime/digest_assembled_latest.json

и собирает три текстовых блока:
1) Основной связный текст сводки (предпочтительно из editorial_chain.final_text).
2) Список источников (URL с краткими подписями).
3) Служебная информация (таймстемп, режим, ограничения источников).

Каждый блок записывается в отдельный .txt-файл в digest/runtime/:
- telegram_digest_text.txt
- telegram_digest_sources.txt
- telegram_digest_meta.txt

Выводит в stdout JSON с путями к файлам:
  {"status": "ok", "text_file": "...", "sources_file": "...", "meta_file": "..."}
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
EDITORIAL_FILE = RUNTIME_DIR / "editorial_chain_latest.json"
ASSEMBLED_FILE = RUNTIME_DIR / "digest_assembled_latest.json"
# * Local final proofreading output (final_redactor.py); preferred when fresh.
REDACTED_FILE = RUNTIME_DIR / "digest_redacted_latest.json"

TEXT_FILE = RUNTIME_DIR / "telegram_digest_text.txt"
SOURCES_FILE = RUNTIME_DIR / "telegram_digest_sources.txt"
META_FILE = RUNTIME_DIR / "telegram_digest_meta.txt"


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _safe_str(val: Any) -> str:
    if isinstance(val, str):
        return val
    try:
        return json.dumps(val, ensure_ascii=False)
    except TypeError:
        return str(val)


def _build_main_text(
    draft: Dict[str, Any],
    assessments: Dict[str, Any],
    editorial: Dict[str, Any],
    assembled: Dict[str, Any],
) -> str:
    # * Высший приоритет: локальная финальная вычитка (final_redactor).
    # * Используется только если проход принят и относится к текущему черновику
    # * (защита от устаревшего digest_redacted_latest.json при пропуске стадии).
    redacted = _load_json(REDACTED_FILE)
    if isinstance(redacted, dict) and redacted.get("accepted"):
        red_text = _safe_str(redacted.get("final_text") or "").strip()
        draft_gen = _safe_str(draft.get("generated_at_utc") or "").strip()
        red_gen = _safe_str(redacted.get("source_generated_at") or "").strip()
        if red_text and (not draft_gen or draft_gen == red_gen):
            return red_text

    # * Приоритет: финальный текст редакционной цепочки.
    final_text = _safe_str((editorial.get("final_text") if isinstance(editorial, dict) else "") or "").strip()
    if final_text:
        return final_text

    asm_text = _safe_str((assembled.get("digest_text") if isinstance(assembled, dict) else "") or "").strip()
    if asm_text and str(assembled.get("status") or "").lower() in ("ok", "degraded"):
        return asm_text

    # * Бэкап: связный текст без шаблонных разделов.
    lines: List[str] = []
    title = _safe_str(draft.get("title") or "Военно-политическая сводка").strip()
    pub = _safe_str(draft.get("publication_date") or "").strip()
    report_type = _safe_str(draft.get("report_type") or "daily").strip().lower()
    if pub:
        lines.append(f"{title}\n{pub}\n")
    else:
        lines.append(f"{title}\n")

    main_thesis = _safe_str(draft.get("main_thesis") or "").strip()
    if main_thesis:
        lines.append(main_thesis)

    rf_conclusion = _safe_str(draft.get("rf_conclusion") or "").strip()
    if rf_conclusion and report_type.startswith("weekly"):
        lines.append("\nВывод по значимости для интересов РФ.")
        lines.append(rf_conclusion)

    items = assessments.get("news_assessments") or []
    if isinstance(items, list) and items:
        lines.append("\nКлючевые события периода развиваются следующим образом.")
        for it in items[:15]:
            if not isinstance(it, dict):
                continue
            thesis = _safe_str(it.get("thesis") or "").strip()
            if not thesis:
                continue
            lines.append(thesis)

    return "\n".join(lines).strip()


def _build_sources_block(assessments: Dict[str, Any]) -> str:
    items = assessments.get("news_assessments") or []
    if not isinstance(items, list) or not items:
        return "Источники: нет верифицированных событий или список пуст."

    lines: List[str] = []
    lines.append("Ссылки на источники (агрегировано по событиям):")

    seen_urls: set[str] = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        thesis = _safe_str(it.get("thesis") or "").strip()
        citations = it.get("citations") or []
        if not isinstance(citations, list):
            continue
        for c in citations:
            if not isinstance(c, dict):
                continue
            url = _safe_str(c.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            source_title = _safe_str(c.get("title") or thesis or "Источник").strip()
            lines.append(f"- {source_title}\n  {url}")

    if len(lines) == 1:
        return "Источники: в оценках новостей нет ссылок (citations)."
    return "\n".join(lines)


def _build_meta_block(draft: Dict[str, Any], assessments: Dict[str, Any]) -> str:
    mode = draft.get("report_type") or "daily"
    pub = _safe_str(draft.get("publication_date") or "").strip()
    generated = _safe_str(draft.get("generated_at_utc") or "").strip()
    now_utc = datetime.now(timezone.utc).isoformat()
    notes = _safe_str(
        (draft.get("editorial_notes") or assessments.get("source_availability_report", {}).get("note") or "")
    ).strip()

    lines: List[str] = []
    lines.append("Служебная информация по дайджесту.")
    lines.append(f"- Режим: {mode}")
    if pub:
        lines.append(f"- Временная метка публикации: {pub}")
    if generated:
        lines.append(f"- generated_at_utc (черновик): {generated}")
    lines.append(f"- telegram_bundle_generated_at_utc: {now_utc}")

    if notes:
        lines.append("")
        lines.append("Ограничения источников / редакторские пометки:")
        lines.append(notes)

    return "\n".join(lines)


def main() -> int:
    draft = _load_json(DRAFT_FILE)
    assessments = _load_json(ASSESSMENTS_FILE)
    editorial = _load_json(EDITORIAL_FILE)
    assembled = _load_json(ASSEMBLED_FILE)

    if not draft:
        print(json.dumps({"status": "error", "reason": "missing_draft"}, ensure_ascii=False))
        return 2

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    text_block = _build_main_text(draft, assessments, editorial, assembled)
    sources_block = _build_sources_block(assessments)
    meta_block = _build_meta_block(draft, assessments)

    TEXT_FILE.write_text(text_block, encoding="utf-8")
    SOURCES_FILE.write_text(sources_block, encoding="utf-8")
    META_FILE.write_text(meta_block, encoding="utf-8")

    out = {
        "status": "ok",
        "text_file": str(TEXT_FILE),
        "sources_file": str(SOURCES_FILE),
        "meta_file": str(META_FILE),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

