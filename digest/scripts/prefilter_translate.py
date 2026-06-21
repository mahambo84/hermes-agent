#!/usr/bin/env python3
"""Pre-hybrid translation for candidates without Latin/Cyrillic (AR/CJK/etc.)."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_CJK_RE = re.compile(r"[\u4E00-\u9FFF\u3400-\u4DBF\uF900-\uFAFF]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
_LATIN_RE = re.compile(r"[a-zA-Z]")

DEFAULT_BASE_URL = "http://192.168.2.107:1234/v1"
DEFAULT_MODEL = "qwen/qwen3.5-9b"
PROVIDERS = {
    "custom:lmstudio": (DEFAULT_BASE_URL, "LMSTUDIO_API_KEY", DEFAULT_MODEL),
    "GigaChat": ("http://localhost:8080/v1", "GIGACHAT_API_KEY", "GigaChat"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "qwen/qwen3-vl-235b-a22b-thinking"),
}

_TRANSLATE_PROMPT = (
    "Переведи военно-политические новости на русский язык. Верни только JSON-массив без пояснений. "
    'Формат элемента: {{"id":"...","title_ru":"...","body_ru":"..."}}. '
    "Сохраняй имена, топонимы и названия организаций; не добавляй фактов. "
    "body_ru — краткий перевод фрагмента (до 500 символов) или пустая строка.\n\n"
    "Вход:\n{items_json}"
)


def enabled() -> bool:
    return os.getenv("HERMES_PREFILTER_TRANSLATE", "0").strip().lower() in {"1", "true", "yes", "on"}


def _normalize_text(value: Any) -> str:
    return " ".join(str(value or "").replace("\u00a0", " ").split())


def script_flags(text: str) -> dict[str, bool]:
    blob = _normalize_text(text)
    return {
        "has_arabic": bool(_ARABIC_RE.search(blob)),
        "has_cjk": bool(_CJK_RE.search(blob)),
        "has_cyrillic": bool(_CYRILLIC_RE.search(blob)),
        "has_latin": bool(_LATIN_RE.search(blob)),
    }


def needs_prefilter_translation(title: str, body: str) -> bool:
    """Translate when text is not RU (no Cyrillic) and not Latin-script (no a-z)."""
    flags = script_flags(f"{title} {body}")
    if flags["has_cyrillic"]:
        return False
    if flags["has_latin"]:
        return False
    if flags["has_arabic"] or flags["has_cjk"]:
        return True
    blob = _normalize_text(f"{title} {body}")
    return len(blob) >= 12


def _active_provider() -> str:
    state_path = os.getenv(
        "HERMES_MODEL_DISPATCHER_STATE",
        "/home/maksim/.hermes/digest/runtime/model_dispatcher_state.json",
    )
    try:
        raw = json.loads(open(state_path, encoding="utf-8").read())
        return str(raw.get("active_provider") or "custom:lmstudio")
    except Exception:  # noqa: BLE001
        return "custom:lmstudio"


def _call_llm(provider: str, prompt: str, timeout_sec: int) -> str:
    base_url = os.getenv("HERMES_PREFILTER_TRANSLATE_BASE_URL", "").strip()
    model = os.getenv("HERMES_PREFILTER_TRANSLATE_MODEL", "").strip()
    key_env = "LMSTUDIO_API_KEY"
    if not base_url or not model:
        p = PROVIDERS.get(provider, PROVIDERS["custom:lmstudio"])
        base_url = base_url or p[0]
        key_env = p[1]
        model = model or p[2]
    api_key = os.environ.get(key_env, "lm-studio")
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 2000,
        "stream": False,
    }
    try:
        from lmstudio_chat import lmstudio_chat_payload_extras

        # * ttl is LM Studio-only; gating by provider keeps it out of GigaChat/OpenRouter.
        body.update(lmstudio_chat_payload_extras(provider))
    except ImportError:
        pass
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
        body = json.loads(resp.read().decode("utf-8", errors="ignore"))
    return (((body.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""


def _parse_translation_rows(raw: str) -> list[dict[str, Any]]:
    cleaned = (raw or "").strip()
    if "```" in cleaned:
        parts = [p.strip() for p in cleaned.split("```") if p.strip()]
        cleaned = parts[-1]
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        idx = cleaned.find("[")
        if idx < 0:
            return []
        try:
            parsed = json.loads(cleaned[idx:])
        except json.JSONDecodeError:
            return []
    return parsed if isinstance(parsed, list) else []


def _translate_batch(batch: list[dict[str, str]], provider: str, timeout_sec: int) -> dict[str, dict[str, str]]:
    if not batch:
        return {}
    items_json = json.dumps(batch, ensure_ascii=False)[:12000]
    prompt = _TRANSLATE_PROMPT.format(items_json=items_json)
    try:
        raw = _call_llm(provider, prompt, timeout_sec)
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        return {"__error__": str(exc)}
    out: dict[str, dict[str, str]] = {}
    for row in _parse_translation_rows(raw):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("id") or "").strip()
        if not cid:
            continue
        title_ru = _normalize_text(row.get("title_ru") or row.get("title") or "")
        body_ru = _normalize_text(row.get("body_ru") or row.get("body") or "")
        if title_ru:
            out[cid] = {"title_ru": title_ru, "body_ru": body_ru}
    return out


def apply_prefilter_translations(
    candidates: list[dict],
    *,
    filter_metrics: dict | None = None,
) -> dict[str, Any]:
    """Fill title_for_match/body_for_match; keep original title/body."""
    metrics: dict[str, Any] = {
        "enabled": enabled(),
        "candidates_total": len(candidates),
        "needs_translation": 0,
        "translated_ok": 0,
        "translate_errors": 0,
        "skipped_latin_or_cyrillic": 0,
    }
    if not enabled():
        if filter_metrics is not None:
            filter_metrics["prefilter_translate"] = metrics
        return metrics

    body_cap = max(80, int(os.getenv("HERMES_PREFILTER_TRANSLATE_BODY_CHARS", "600").strip() or "600"))
    max_items = max(1, int(os.getenv("HERMES_PREFILTER_TRANSLATE_MAX_ITEMS", "80").strip() or "80"))
    batch_size = max(1, int(os.getenv("HERMES_PREFILTER_TRANSLATE_BATCH_SIZE", "8").strip() or "8"))
    timeout_sec = max(30, int(os.getenv("HERMES_PREFILTER_TRANSLATE_TIMEOUT_SEC", "90").strip() or "90"))
    max_workers = max(1, int(os.getenv("HERMES_PREFILTER_TRANSLATE_WORKERS", "2").strip() or "2"))

    pending: list[dict] = []
    for item in candidates:
        title = _normalize_text(item.get("title"))
        body = _normalize_text(item.get("body") or item.get("full_text") or "")[:body_cap]
        if not needs_prefilter_translation(title, body):
            metrics["skipped_latin_or_cyrillic"] += 1
            item.setdefault("translation_status", "skipped_script")
            continue
        metrics["needs_translation"] += 1
        pending.append(
            {
                "candidate_id": str(item.get("candidate_id") or ""),
                "title": title,
                "body": body,
                "item": item,
            }
        )

    pending = pending[:max_items]
    if not pending:
        if filter_metrics is not None:
            filter_metrics["prefilter_translate"] = metrics
        return metrics

    provider = _active_provider()
    batches: list[list[dict[str, str]]] = []
    for i in range(0, len(pending), batch_size):
        chunk = pending[i : i + batch_size]
        batches.append(
            [
                {
                    "id": row["candidate_id"],
                    "title": row["title"],
                    "body": row["body"],
                }
                for row in chunk
            ]
        )

    merged: dict[str, dict[str, str]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_translate_batch, b, provider, timeout_sec): b for b in batches}
        for fut in as_completed(futures):
            result = fut.result()
            if "__error__" in result:
                metrics["translate_errors"] += 1
                metrics.setdefault("translate_error_sample", str(result["__error__"])[:200])
                continue
            merged.update(result)

    id_to_item = {str(p["candidate_id"]): p["item"] for p in pending}
    for cid, tr in merged.items():
        item = id_to_item.get(cid)
        if not item:
            continue
        title_ru = tr.get("title_ru", "")
        if not title_ru:
            continue
        item["title_original"] = item.get("title")
        item["body_original"] = item.get("body")
        item["title_for_match"] = title_ru
        body_ru = tr.get("body_ru", "")
        if body_ru:
            item["body_for_match"] = body_ru[:body_cap]
        else:
            item["body_for_match"] = item.get("body") or ""
        item["translation_status"] = "ok"
        metrics["translated_ok"] += 1

    for row in pending:
        item = row["item"]
        if item.get("translation_status") == "ok":
            continue
        item["translation_status"] = "error"
        flags = script_flags(f"{row['title']} {row['body']}")
        if flags["has_arabic"] or flags["has_cjk"]:
            item["hybrid_decision_prefilter_override"] = "review"
        metrics["translate_errors"] += 1

    if filter_metrics is not None:
        filter_metrics["prefilter_translate"] = metrics
    return metrics


def hybrid_match_fields(item: dict) -> tuple[str, str, str]:
    """Title/body/feed for keyword hybrid (translated when available)."""
    title = _normalize_text(item.get("title_for_match") or item.get("title"))
    body = _normalize_text(item.get("body_for_match") or item.get("body") or "")
    feed = _normalize_text(item.get("source_feed") or item.get("feed"))
    return title, body, feed


def vector_match_fields(item: dict) -> dict[str, Any]:
    """Shallow copy for vector stage with translated text when present."""
    out = dict(item)
    if item.get("title_for_match"):
        out["title"] = item.get("title_for_match")
        out["body"] = item.get("body_for_match") or item.get("body") or ""
        if item.get("full_text_for_match"):
            out["full_text"] = item.get("full_text_for_match")
        elif item.get("body_for_match") and len(str(item.get("body_for_match") or "")) >= 120:
            out["full_text"] = item.get("body_for_match")
    return out
