#!/usr/bin/env python3
"""
Редакторский шлюз перед публикацией.
Проверяет базовые ограничения и критичные нарушения по digest_style_rules.yaml.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml


STYLE_RULES_PATH = Path("/home/maksim/.hermes/digest_style_rules.yaml")


def load_rules() -> dict:
    return yaml.safe_load(STYLE_RULES_PATH.read_text(encoding="utf-8"))


def normalize_text(text: str) -> str:
    return " ".join(text.split())


def validate(text: str, rules: dict) -> dict:
    blockers: list[str] = []
    warnings: list[str] = []

    meta = rules.get("meta", {})
    max_symbols = int(meta.get("max_symbols", 10000))
    if len(text) > max_symbols:
        blockers.append(f"Превышен лимит символов: {len(text)} > {max_symbols}")

    lc_text = text.lower()
    if "интерес" not in lc_text or "рф" not in lc_text:
        blockers.append("Нет явной привязки к интересам РФ")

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

    approved = len(blockers) == 0
    return {
        "approved": approved,
        "blockers": blockers,
        "warnings": warnings,
        "char_count": len(text),
        "rules_version": rules.get("version", "unknown"),
    }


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
    args = parser.parse_args()

    input_file = Path(args.input_file)
    text = normalize_text(input_file.read_text(encoding="utf-8"))
    rules = load_rules()

    result = validate(text, rules)
    assessments_payload = None
    if args.assessments_file:
        assessments_payload = json.loads(Path(args.assessments_file).read_text(encoding="utf-8"))
    extra = validate_availability_and_attribution(assessments_payload)
    result["blockers"].extend(extra.get("blockers", []))
    result["warnings"].extend(extra.get("warnings", []))
    result["approved"] = len(result["blockers"]) == 0
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if not result["approved"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
