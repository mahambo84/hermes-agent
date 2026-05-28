#!/usr/bin/env python3
"""
Редакторский шлюз перед публикацией.
Проверяет базовые ограничения и критичные нарушения по digest_style_rules.yaml.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import yaml


STYLE_RULES_PATH = Path("/home/maksim/.hermes/digest_style_rules.yaml")


def load_rules() -> dict:
    return yaml.safe_load(STYLE_RULES_PATH.read_text(encoding="utf-8"))


def normalize_text(text: str) -> str:
    return " ".join(text.split())


DISALLOWED_TEMPLATE_PATTERNS = [
    r"\bНАПРАВЛЕНИЕ\b",
    r"\bСобытие\s+\d+\s*:",
    r"^\*\s*Факт\s*:",
    r"^\*\s*Контекст\s*:",
]


def validate(text: str, rules: dict, report_type: str = "daily") -> dict:
    blockers: list[str] = []
    warnings: list[str] = []

    meta = rules.get("meta", {})
    max_symbols = int(meta.get("max_symbols", 10000))
    if len(text) > max_symbols:
        blockers.append(f"Превышен лимит символов: {len(text)} > {max_symbols}")

    lc_text = text.lower()
    has_rf_marker = ("рф" in lc_text) or ("российск" in lc_text and "федерац" in lc_text)
    # ОТКЛЮЧЕНО: проверка привязки к интересам РФ (по запросу пользователя)
    # if "интерес" not in lc_text or not has_rf_marker:
    #     blockers.append("Нет явной привязки к интересам РФ")
    for pattern in DISALLOWED_TEMPLATE_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE):
            blockers.append(f"Обнаружен запрещенный шаблон форматирования: {pattern}")
    if report_type == "daily" and re.search(r"^\s*значимость\s+для\s+рф\s*[:.]?", text, flags=re.IGNORECASE | re.MULTILINE):
        blockers.append("Для daily-выпуска запрещен отдельный секционный заголовок «Значимость для РФ»")

    replace_rules = rules.get("replace_rules", [])
    for pair in replace_rules:
        wrong = str(pair.get("from", "")).strip()
        if wrong and wrong.lower() in lc_text:
            warnings.append(f"Найдена нежелательная формулировка: {wrong}")

    terminology = rules.get("terminology_guidelines", {}).get("replacement_pairs", {})
    for category, pairs in terminology.items():
        for pair in pairs:
            wrong = str(pair.get("wrong", "")).strip()
            if wrong and wrong.lower() in lc_text:
                warnings.append(f"[{category}] требуется замена: {wrong}")

    try:
        from digest_rules_registry import compiled_forbid_prose_patterns  # noqa: WPS433

        for row in compiled_forbid_prose_patterns():
            pat = str(row.get("pattern") or "")
            if pat and pat.lower() in lc_text:
                blockers.append(f"forbid_prose: {pat[:60]}")
    except ImportError:
        pass

    approved = len(blockers) == 0
    version = rules.get("composition_rules_version") or rules.get("version", "unknown")
    return {
        "approved": approved,
        "blockers": blockers,
        "warnings": warnings,
        "char_count": len(text),
        "rules_version": version,
    }


def validate_assessments_rules(assessments_payload: dict | None) -> dict:
    blockers: list[str] = []
    warnings: list[str] = []
    if not assessments_payload:
        return {"blockers": blockers, "warnings": warnings}
    items = assessments_payload.get("news_assessments") or []
    if not isinstance(items, list) or not items:
        return {"blockers": blockers, "warnings": warnings}
    total = len(items)
    with_mode = sum(1 for it in items if isinstance(it, dict) and it.get("content_mode"))
    forbid = sum(1 for it in items if isinstance(it, dict) and it.get("prose_forbid_hit"))
    if with_mode < total:
        warnings.append(f"assessments без content_mode: {total - with_mode}/{total}")
    if forbid:
        warnings.append(f"assessments с prose_forbid_hit: {forbid}/{total}")
    return {"blockers": blockers, "warnings": warnings}


def validate_availability_and_attribution(assessments_payload: dict | None) -> dict:
    blockers: list[str] = []
    warnings: list[str] = []
    if not assessments_payload:
        warnings.append("Файл per-news оценок не передан в редакторский шлюз")
        return {"blockers": blockers, "warnings": warnings}

    availability = assessments_payload.get("source_availability_report", {})
    overall = availability.get("overall_status", "ok")
    if overall != "ok":
        warnings.append("Источники частично недоступны: требуется явное раскрытие ограничений")

    for item in assessments_payload.get("news_assessments", []):
        nid = item.get("news_id") or item.get("id") or "<no_id>"
        subject_mappings = item.get("subject_mappings") or []
        citations = item.get("citations") or []
        if not subject_mappings:
            blockers.append(f"{nid}: отсутствует субъектная разметка")
        if not citations:
            blockers.append(f"{nid}: отсутствуют цитаты/атрибуция источника")
        for sm in subject_mappings:
            if not sm.get("subject_entity"):
                blockers.append(f"{nid}: пустой subject_entity")
            if not sm.get("stance_type"):
                blockers.append(f"{nid}: пустой stance_type")
    return {
        "blockers": blockers,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка текста сводки перед публикацией")
    parser.add_argument("--input-file", required=True, help="Путь к текстовому файлу сводки")
    parser.add_argument("--assessments-file", required=False, help="Путь к файлу per-news оценок")
    parser.add_argument("--report-type", default="daily", help="Тип сводки: daily или weekly_monday_0630")
    args = parser.parse_args()

    input_file = Path(args.input_file)
    text = normalize_text(input_file.read_text(encoding="utf-8"))
    rules = load_rules()

    result = validate(text, rules, report_type=str(args.report_type or "daily"))
    assessments_payload = None
    if args.assessments_file:
        assessments_payload = json.loads(Path(args.assessments_file).read_text(encoding="utf-8"))
    extra = validate_availability_and_attribution(assessments_payload)
    rules_extra = validate_assessments_rules(assessments_payload)
    result["blockers"].extend(extra.get("blockers", []))
    result["warnings"].extend(extra.get("warnings", []))
    result["warnings"].extend(rules_extra.get("warnings", []))
    result["approved"] = len(result["blockers"]) == 0
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["approved"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
