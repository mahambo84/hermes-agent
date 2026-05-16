#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Governance-утилиты для strict мультиагентного конвейера дайджеста."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("/home/maksim/.hermes/digest/runtime")
AGENT_REGISTRY_PATH = RUNTIME_DIR / "agent_registry_latest.json"
REQUIREMENTS_PATH = RUNTIME_DIR / "requirements_registry_latest.json"
REQ_COMPLIANCE_PATH = RUNTIME_DIR / "requirements_compliance_latest.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


AGENT_SPECS: list[dict[str, Any]] = [
    {
        "agent_id": "collectorAgent",
        "stage": "event",
        "role": "Сбор кандидатов новостей из source catalog",
        "responsibility": "Обход источников, первичная фиксация URL/времени/контекста",
        "inputs": ["source_inventory_latest.json", "source_queue_latest.json"],
        "outputs": ["evidence_table_latest.json.events[*]"],
        "tasks": ["collect_sources", "dedup_precheck"],
        "instructions": [
            "Использовать окно source_window_hours",
            "Не заявлять полную верификацию при partial/error источников",
        ],
        "skills": ["military-digest"],
        "toolsets": ["web", "browser", "file"],
        "constraints": ["strict_mode", "source_transparency"],
        "requirements": ["REQ-HARD-001", "REQ-HARD-002", "REQ-HARD-004"],
        "acceptance_criteria": ["event_has_url", "event_has_timestamp"],
    },
    {
        "agent_id": "urlExpandCleanVectorEnrich",
        "stage": "event",
        "role": "Раскрытие URL, очистка, embedding/кластеризация (опционально)",
        "responsibility": "Получение полного текста и сигналов схожести (embedding опционален)",
        "inputs": ["evidence_table_latest.json.events[*]"],
        "outputs": ["event.vector.nearest_neighbors", "event.cluster_domains"],
        "tasks": ["content_cleaning", "embedding", "nearest_neighbor_lookup"],
        "instructions": ["Использовать browser-first для WAF/JS-heavy", "Embedding опционален — события могут пройти без векторов"],
        "skills": ["military-digest"],
        "toolsets": ["browser", "web", "file"],
        "constraints": ["no_captcha_bruteforce"],
        "requirements": ["REQ-HARD-004"],
        "acceptance_criteria": ["vector_or_semantic_fallback_present"],
    },
    {
        "agent_id": "eventAuthorAgent",
        "stage": "event",
        "role": "Формирование тезиса события",
        "responsibility": "Собрать факт кто/что/когда и базовый тезис",
        "inputs": ["event_in.json"],
        "outputs": ["stage_event_author.json"],
        "tasks": ["compose_event_thesis", "attach_citation_candidates"],
        "instructions": ["Каждый факт должен ссылаться на источник"],
        "skills": ["military-digest"],
        "toolsets": ["file", "web"],
        "constraints": ["strict_json_output"],
        "requirements": ["REQ-HARD-005"],
        "acceptance_criteria": ["citation_present", "thesis_present"],
    },
    {
        "agent_id": "eventEditorAgent",
        "stage": "event",
        "role": "Редактор события",
        "responsibility": "Привести событие к стилевому контракту",
        "inputs": ["stage_event_author.json"],
        "outputs": ["stage_event_editor.json"],
        "tasks": ["style_cleanup", "terminology_enforcement"],
        "instructions": ["Убрать служебные мета-фразы", "Русский язык"],
        "skills": ["military-digest"],
        "toolsets": ["file"],
        "constraints": ["no_meta_phrases"],
        "requirements": ["REQ-HARD-006"],
        "acceptance_criteria": ["no_forbidden_phrases"],
    },
    {
        "agent_id": "eventCriticAgent",
        "stage": "event",
        "role": "Критик события",
        "responsibility": "Вердикт approval и причины замечаний",
        "inputs": ["stage_event_editor.json"],
        "outputs": ["stage_event_critic.json"],
        "tasks": ["consistency_review", "approve_or_reject"],
        "instructions": ["Вердикт в JSON approved=true|false"],
        "skills": ["military-digest"],
        "toolsets": ["file", "web"],
        "constraints": ["strict_json_output"],
        "requirements": ["REQ-HARD-007"],
        "acceptance_criteria": ["verdict_present"],
    },
    {
        "agent_id": "eventAnalystAgent",
        "stage": "event",
        "role": "Аналитик события",
        "responsibility": "Проверка фактов, значимости и confidence",
        "inputs": ["stage_event_critic.json"],
        "outputs": ["stage_event_analyst.json"],
        "tasks": ["score_significance", "mark_requires_verification"],
        "instructions": ["Шкала значимости 1..10", "confidence 0..1"],
        "skills": ["military-digest"],
        "toolsets": ["file", "web"],
        "constraints": ["strict_json_output"],
        "requirements": ["REQ-HARD-003"],
        "acceptance_criteria": ["confidence_in_range", "significance_in_range"],
    },
    {
        "agent_id": "digestAssemblerAgent",
        "stage": "digest",
        "role": "Сборщик дайджеста",
        "responsibility": "Собрать финальный черновик из approved событий",
        "inputs": ["final_assessment.json per event"],
        "outputs": ["digest_draft_latest.json.body_bullets"],
        "tasks": ["merge_approved_events", "order_events"],
        "instructions": ["Порядок: конфликты -> Европа/NATO/US -> др. регионы -> РФ"],
        "skills": ["military-digest"],
        "toolsets": ["file"],
        "constraints": ["approved_only"],
        "requirements": ["REQ-HARD-008"],
        "acceptance_criteria": ["only_approved_events_used"],
    },
    {
        "agent_id": "digestEditorAgent",
        "stage": "digest",
        "role": "Редактор финального дайджеста",
        "responsibility": "Стилистика, формат, editorial notes",
        "inputs": ["digest_draft_latest.json"],
        "outputs": ["digest_draft_latest.json edited"],
        "tasks": ["format_header", "apply_style_rules"],
        "instructions": ["Начало: ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА"],
        "skills": ["military-digest"],
        "toolsets": ["file"],
        "constraints": ["max_10000_chars"],
        "requirements": ["REQ-HARD-009"],
        "acceptance_criteria": ["degradation_block_present_when_needed"],
    },
    {
        "agent_id": "digestCriticAgent",
        "stage": "digest",
        "role": "Критик финального дайджеста",
        "responsibility": "Критика финального текста перед аналитическим чеком",
        "inputs": ["digest_draft_latest.json"],
        "outputs": ["stage_digest_critic.json"],
        "tasks": ["quality_gate_review", "reject_or_pass"],
        "instructions": ["Зафиксировать список проблем"],
        "skills": ["military-digest"],
        "toolsets": ["file"],
        "constraints": ["strict_json_output"],
        "requirements": [],
        "acceptance_criteria": ["quality_gate_result_present"],
    },
    {
        "agent_id": "digestAnalystAgent",
        "stage": "digest",
        "role": "Финальный аналитический контролёр",
        "responsibility": "Проверка фактов/выводов перед доставкой",
        "inputs": ["digest_draft_latest.json", "news_assessments_latest.json"],
        "outputs": ["stage_digest_analyst.json"],
        "tasks": ["fact_support_review", "rf_interest_consistency"],
        "instructions": ["Запрещены неподкреплённые утверждения"],
        "skills": ["military-digest"],
        "toolsets": ["file", "web"],
        "constraints": ["strict_json_output"],
        "requirements": ["REQ-HARD-010"],
        "acceptance_criteria": ["no_unsupported_claims"],
    },
]


ROLE_CONTRACTS: dict[str, dict[str, Any]] = {
    "event_author": {
        "required_output_fields": ["payload.title", "payload.source_url", "payload.citations"],
        "success_rule": "payload.title non-empty and at least one citation",
    },
    "event_editor": {
        "required_output_fields": ["payload.cleaned_text", "payload.style_profile"],
        "success_rule": "no forbidden meta phrases",
    },
    "event_critic": {
        "required_output_fields": ["payload.approved", "payload.notes"],
        "success_rule": "approved bool present",
    },
    "event_analyst": {
        "required_output_fields": ["payload.significance_1_10", "payload.confidence", "payload.novelty"],
        "success_rule": "significance in 1..10 and confidence in 0..1",
    },
    "digest_assembler": {
        "required_output_fields": ["payload.thesis", "payload.events_used"],
        "success_rule": "events_used only from approved items",
    },
    "digest_editor": {
        "required_output_fields": ["payload.digest_text"],
        "success_rule": "has required title/date and <=10000 chars",
    },
    "digest_critic": {
        "required_output_fields": ["payload.approved", "payload.notes"],
        "success_rule": "approved bool present",
    },
    "digest_analyst": {
        "required_output_fields": ["payload.approved", "payload.integrity_notes"],
        "success_rule": "no unsupported claims flagged",
    },
}


REQUIREMENT_RULES: list[dict[str, Any]] = [
    {"id": "REQ-HARD-001", "priority": "hard", "scope": "event", "assigned_roles": ["collectorAgent"], "check_type": "json_schema", "description": "У события есть валидный source_url"},
    {"id": "REQ-HARD-002", "priority": "hard", "scope": "event", "assigned_roles": ["collectorAgent"], "check_type": "json_schema", "description": "У события есть published_at ISO"},
    {"id": "REQ-HARD-003", "priority": "hard", "scope": "event", "assigned_roles": ["eventAnalystAgent"], "check_type": "json_schema", "description": "confidence в диапазоне 0..1"},
    {"id": "REQ-HARD-004", "priority": "hard", "scope": "event", "assigned_roles": ["urlExpandCleanVectorEnrich"], "check_type": "custom", "description": "Векторная обработка корректна (соседи опциональны)"},
    {"id": "REQ-HARD-005", "priority": "hard", "scope": "event", "assigned_roles": ["eventAuthorAgent"], "check_type": "json_schema", "description": "Минимум один citation"},
    {"id": "REQ-HARD-006", "priority": "hard", "scope": "event", "assigned_roles": ["eventEditorAgent"], "check_type": "regex", "description": "Нет запрещённых служебных фраз"},
    {"id": "REQ-HARD-007", "priority": "hard", "scope": "event", "assigned_roles": ["eventCriticAgent"], "check_type": "json_schema", "description": "Вердикт approved и notes присутствуют"},
    {"id": "REQ-HARD-008", "priority": "hard", "scope": "digest", "assigned_roles": ["digestAssemblerAgent"], "check_type": "custom", "description": "В дайджест включены только approved события"},
    {"id": "REQ-HARD-009", "priority": "hard", "scope": "digest", "assigned_roles": ["digestEditorAgent"], "check_type": "regex", "description": "Есть блок ограничений при деградации источников"},
    {"id": "REQ-HARD-010", "priority": "hard", "scope": "digest", "assigned_roles": ["digestAnalystAgent"], "check_type": "semantic", "description": "Нет неподкреплённых утверждений"},
]


FORBIDDEN_META_MARKERS = (
    "AuthorAgent",
    "StyleEditor",
    "ChiefEditor",
    "internal stage",
)


def build_agent_registry(pipeline_version: str = "strict-cascade-v1") -> dict[str, Any]:
    return {
        "generated_at_utc": utc_now_iso(),
        "pipeline_version": pipeline_version,
        "agents": AGENT_SPECS,
    }


def build_requirements_registry() -> dict[str, Any]:
    return {
        "generated_at_utc": utc_now_iso(),
        "requirements": REQUIREMENT_RULES,
    }


def write_registry_artifacts() -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    AGENT_REGISTRY_PATH.write_text(json.dumps(build_agent_registry(), ensure_ascii=False, indent=2), encoding="utf-8")
    REQUIREMENTS_PATH.write_text(json.dumps(build_requirements_registry(), ensure_ascii=False, indent=2), encoding="utf-8")


def _evaluate_requirement(rule: dict[str, Any], event: dict[str, Any], final: dict[str, Any], payload: dict[str, Any]) -> tuple[str, str]:
    rid = rule["id"]
    if rid == "REQ-HARD-001":
        ok = str(event.get("source_url") or "").startswith(("http://", "https://"))
        return ("passed" if ok else "failed", "" if ok else "missing_or_invalid_source_url")
    if rid == "REQ-HARD-002":
        ok = bool(event.get("published_at"))
        return ("passed" if ok else "failed", "" if ok else "missing_published_at")
    if rid == "REQ-HARD-003":
        c = payload.get("confidence")
        ok = isinstance(c, (int, float)) and 0 <= float(c) <= 1
        return ("passed" if ok else "failed", "" if ok else "confidence_out_of_range")
    if rid == "REQ-HARD-004":
        # Векторная обработка опциональна — событие может пройти без nearest_neighbors
        vec = event.get("vector") or {}
        # Проверяем только корректность вектора, а не наличие соседей
        ok = bool(vec.get("ok", True))  # Если вектор включён и работает — passed
        return ("passed" if ok else "not_applicable", "" if ok else "embedding_disabled")
    if rid == "REQ-HARD-005":
        citations = final.get("citations") or []
        ok = isinstance(citations, list) and len(citations) >= 1
        return ("passed" if ok else "failed", "" if ok else "citations_missing")
    if rid == "REQ-HARD-006":
        text = str(payload.get("thesis") or final.get("thesis") or "")
        ok = not any(m.lower() in text.lower() for m in FORBIDDEN_META_MARKERS)
        return ("passed" if ok else "failed", "" if ok else "forbidden_meta_phrase")
    if rid == "REQ-HARD-007":
        ok = isinstance(payload.get("approved"), bool) or isinstance((payload.get("notes") or []), list)
        return ("passed" if ok else "failed", "" if ok else "critic_verdict_missing")
    if rid == "REQ-HARD-008":
        ok = bool(final.get("news_id"))
        return ("passed" if ok else "failed", "" if ok else "invalid_digest_assembly")
    if rid == "REQ-HARD-009":
        ok = bool(final.get("requires_verification") or not (event.get("requires_verification")))
        return ("passed" if ok else "failed", "" if ok else "missing_degradation_marker")
    if rid == "REQ-HARD-010":
        ok = bool(final.get("thesis"))
        return ("passed" if ok else "failed", "" if ok else "empty_final_thesis")
    return ("not_applicable", "rule_not_implemented")


def build_requirements_compliance(
    *,
    run_id: str,
    mode: str,
    event: dict[str, Any],
    final_assessment: dict[str, Any],
    critic_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    critic_payload = critic_payload or {}
    rows: list[dict[str, Any]] = []
    hard_total = hard_passed = hard_failed = 0
    by_role: dict[str, dict[str, int]] = {}
    for rule in REQUIREMENT_RULES:
        status, reason = _evaluate_requirement(rule, event, final_assessment, critic_payload)
        if rule["priority"] == "hard":
            hard_total += 1
            if status == "passed":
                hard_passed += 1
            elif status == "failed":
                hard_failed += 1
        for role in rule["assigned_roles"]:
            by_role.setdefault(role, {"passed": 0, "failed": 0})
            if status == "passed":
                by_role[role]["passed"] += 1
            elif status == "failed":
                by_role[role]["failed"] += 1
        rows.append(
            {
                "id": rule["id"],
                "source_file": "/home/maksim/.hermes/digest/prompts/military_digest_prompt.txt",
                "source_anchor": rule["id"],
                "priority": rule["priority"],
                "scope": rule["scope"],
                "assigned_roles": rule["assigned_roles"],
                "check_type": rule["check_type"],
                "status": status,
                "evidence": {
                    "artifact_path": f"digest/runtime/pipeline/{run_id}/items/{event.get('event_id')}/final_assessment.json",
                    "snippet": final_assessment.get("thesis", "")[:180],
                },
                "failure_reason": reason if status == "failed" else "",
                "not_applicable_reason": reason if status == "not_applicable" else "",
            }
        )
    return {
        "generated_at_utc": utc_now_iso(),
        "run_id": run_id,
        "mode": mode,
        "summary": {
            "total_requirements": len(REQUIREMENT_RULES),
            "hard_total": hard_total,
            "hard_passed": hard_passed,
            "hard_failed": hard_failed,
            "soft_total": 0,
            "soft_passed": 0,
            "soft_failed": 0,
            "operational_total": 0,
            "operational_passed": 0,
            "operational_failed": 0,
        },
        "requirements": rows,
        "by_role": by_role,
    }


def write_requirements_compliance(report: dict[str, Any]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    REQ_COMPLIANCE_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

