#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse delegate_task JSON responses for digest pipeline stages."""

from __future__ import annotations

import json
import re
from typing import Any

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_TOOL_ERROR_MARKERS = ("tool_error", '"error":', "delegation depth limit")


def parse_delegate_raw(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Return parsed delegate_task JSON or ``{"_parse_error": ...}``."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    text = str(raw).strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return {"_parse_error": str(exc), "_raw_preview": text[:500]}
    return data if isinstance(data, dict) else {}


def parse_json_from_summary(summary: str | None) -> dict[str, Any]:
    """Публичный парсер JSON из summary delegate (включая markdown fences)."""
    return _parse_json_from_summary(summary)


def extract_decisions_payload(parsed: dict[str, Any]) -> dict[str, Any]:
    """Normalize delegate JSON to a payload dict that may contain ``decisions``."""
    if not isinstance(parsed, dict):
        return {}
    if isinstance(parsed.get("payload"), dict):
        return parsed["payload"]
    if "decisions" in parsed:
        return parsed
    return parsed


def _parse_json_from_summary(summary: str | None) -> dict[str, Any]:
    if not summary:
        return {}
    text = summary.strip()
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    match = re.search(r"\{[\s\S]*\}\s*$", text)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    for fence_match in _JSON_FENCE_RE.finditer(text):
        block = fence_match.group(1).strip()
        if not block.startswith("{"):
            continue
        try:
            parsed = json.loads(block)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _text_from_payload_dict(parsed: dict[str, Any]) -> str:
    payload = parsed.get("payload")
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("text") or payload.get("narrative") or "").strip()


def _looks_like_tool_error(summary: str) -> bool:
    lower = summary[:400].lower()
    return any(marker in lower for marker in _TOOL_ERROR_MARKERS)


def extract_narrative_from_delegate(
    raw: str | dict[str, Any] | None,
    *,
    min_plaintext_len: int = 200,
) -> tuple[str, dict[str, Any]]:
    """Extract narrative text and stage metadata from delegate_task output."""
    data = parse_delegate_raw(raw)
    meta: dict[str, Any] = {
        "parse_ok": "_parse_error" not in data,
        "top_level_error": data.get("error"),
        "delegate_status": None,
        "exit_reason": None,
        "duration_seconds": data.get("total_duration_seconds"),
        "summary_preview": "",
    }
    if data.get("error"):
        meta["delegate_status"] = "failed"
        meta["summary_preview"] = str(data.get("error"))[:500]
        return "", meta
    if "_parse_error" in data:
        meta["delegate_status"] = "failed"
        meta["summary_preview"] = str(data.get("_raw_preview", ""))[:500]
        return "", meta

    results = data.get("results") or []
    if not results or not isinstance(results[0], dict):
        meta["delegate_status"] = "failed"
        meta["summary_preview"] = "empty_results"
        return "", meta

    first = results[0]
    meta["delegate_status"] = first.get("status") or "unknown"
    meta["exit_reason"] = first.get("exit_reason")
    meta["duration_seconds"] = first.get("duration_seconds", meta.get("duration_seconds"))
    if first.get("error"):
        meta["top_level_error"] = first.get("error")
        meta["delegate_status"] = "failed"
        meta["summary_preview"] = str(first.get("error"))[:500]
        return "", meta
    if meta["delegate_status"] == "failed":
        meta["summary_preview"] = str(first.get("error") or first.get("summary") or "")[:500]
        return "", meta

    summary = str(first.get("summary") or "").strip()
    meta["summary_preview"] = summary[:500]

    parsed = parse_json_from_summary(summary)
    text = _text_from_payload_dict(parsed)
    if text:
        return text, meta

    if len(summary) >= min_plaintext_len and not _looks_like_tool_error(summary):
        if _looks_like_delegate_meta_report(summary):
            meta["delegate_status"] = "meta_report_rejected"
            meta["summary_preview"] = summary[:500]
            return "", meta
        return summary, meta

    return "", meta


def _looks_like_delegate_meta_report(text: str) -> bool:
    """Reject agent status reports mistaken for digest body."""
    blob = (text or "").strip()
    if len(blob) < 80:
        return False
    markers = (
        "## Выполнено",
        "Что сделано:",
        "Файлы созданы:",
        'payload":{"text"',
        "Итоговый JSON в формате",
        "Применены все правила стиля",
    )
    if not any(m in blob for m in markers):
        return False
    return "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА" not in blob[:400]


def delegate_stage_meta(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Lightweight metadata without requiring minimum text length."""
    _text, meta = extract_narrative_from_delegate(raw, min_plaintext_len=0)
    meta["extracted_chars"] = len(_text)
    return meta
