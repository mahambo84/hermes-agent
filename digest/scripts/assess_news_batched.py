#!/usr/bin/env python3
"""Batched news assessor — параллельная стадия assessment.

* Читает source_queue_latest.json (или явный --input)
* Делит элементы на батчи (batch_size, default 10)
* Запускает не более max_concurrent_children=3 параллельных воркеров
* Для каждого батча выполняет LLM-вызов через активный provider из
  model_dispatcher (LMStudio → GigaChat → OpenRouter)
* Результаты складывает в news_assessments_latest.json

Дизайн-выбор: НЕ полагаемся на agentic delegate_task (он недоступен из cron-конвейера),
а делаем direct LLM с тем же приоритетом провайдеров. Это обеспечивает
параллельность без зависимости от runtime агента.

Структура вывода:
{
  "generated_at_utc": "...",
  "active_provider": "...",
  "batch_size": 10,
  "max_concurrent_children": 3,
  "news_assessments": [
    {"id": "...", "thesis": "...", "significance_1_10": 0..10, "rationale": "..."}
  ],
  "errors": [...]
}
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/home/maksim/.hermes/digest")
RUNTIME_DIR = ROOT / "runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

INPUT_QUEUE = RUNTIME_DIR / "source_queue_latest.json"
OUTPUT_FILE = RUNTIME_DIR / "news_assessments_latest.json"
DISPATCHER_STATE = RUNTIME_DIR / "model_dispatcher_state.json"

DEFAULT_BATCH_SIZE = 10
DEFAULT_MAX_CONCURRENT = max(
    1,
    int(os.getenv("HERMES_DIGEST_ASSESS_MAX_CONCURRENT", "3").strip() or "3"),
)
DEFAULT_TIMEOUT_S = 90

PROVIDERS = {
    "custom:lmstudio": ("http://192.168.2.107:1234/v1", "LMSTUDIO_API_KEY", "qwen/qwen3.5-9b"),
    "GigaChat": ("http://localhost:8080/v1", "GIGACHAT_API_KEY", "GigaChat"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "qwen/qwen3-vl-235b-a22b-thinking"),
}

def _prompt_template(batch_items: list[dict] | None = None) -> str:
    try:
        from digest_assessment_rules import build_assessment_llm_prompt  # noqa: WPS433

        return build_assessment_llm_prompt(batch_items=batch_items)
    except ImportError:
        return (
            "Ты — аналитик военно-политических новостей. Для каждой новости из батча "
            'верни JSON: {"id":..., "thesis":..., "significance_1_10": 1-10, '
            '"rationale": "..."}. Значимость определяется по влиянию на конфликты '
            "(Ukraine/MiddleEast/US-Israel-Iran/Russia/NATO/Europe).\n\n"
            "БАТЧ:\n{items_json}\n\n"
            "Ответь только массивом JSON без обёрток."
        )


def get_active_provider() -> str:
    if DISPATCHER_STATE.exists():
        try:
            state = json.loads(DISPATCHER_STATE.read_text(encoding="utf-8"))
            return state.get("active_provider") or "custom:lmstudio"
        except Exception:  # noqa: BLE001
            pass
    return "custom:lmstudio"


def call_llm_chat(provider: str, prompt: str, timeout: int = DEFAULT_TIMEOUT_S) -> str:
    base_url, key_env, model = PROVIDERS[provider]
    api_key = os.environ.get(key_env, "lm-studio")
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 1500,
        "stream": False,
    }
    try:
        from lmstudio_chat import lmstudio_chat_payload_extras

        # * ttl is LM Studio-only; gating by provider keeps it out of GigaChat/OpenRouter.
        body.update(lmstudio_chat_payload_extras(provider))
    except ImportError:
        pass
    payload = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=payload,
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        body = json.loads(resp.read().decode("utf-8"))
    return ((body.get("choices") or [{}])[0].get("message") or {}).get("content", "")


def assess_batch(provider: str, batch_idx: int, items: list[dict]) -> dict:
    items_json = json.dumps(items, ensure_ascii=False, indent=2)[:6000]
    prompt = _prompt_template(items).format(items_json=items_json)
    try:
        raw = call_llm_chat(provider, prompt)
    except urllib.error.URLError as exc:
        return {"batch": batch_idx, "ok": False, "error": str(exc), "items": items}
    except Exception as exc:  # noqa: BLE001
        return {"batch": batch_idx, "ok": False, "error": str(exc), "items": items}
    # ! Достаём первое валидное JSON-вхождение
    parsed = []
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").lstrip("json").strip()
    try:
        parsed = json.loads(cleaned)
    except Exception:  # noqa: BLE001
        # ? Иногда модель добавляет префикс — пытаемся найти первый '['
        idx = cleaned.find("[")
        if idx >= 0:
            try:
                parsed = json.loads(cleaned[idx:])
            except Exception:  # noqa: BLE001
                parsed = []
    return {
        "batch": batch_idx,
        "ok": bool(parsed),
        "assessments": parsed,
        "raw_preview": raw[:300],
    }


def chunked(items: list, size: int) -> list[list]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def load_queue(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    return data.get("items") or data.get("queue") or []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(INPUT_QUEUE))
    parser.add_argument("--output", default=str(OUTPUT_FILE))
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--max-concurrent", type=int, default=DEFAULT_MAX_CONCURRENT)
    parser.add_argument("--provider", default=None, help="Override active provider")
    args = parser.parse_args()

    items = load_queue(Path(args.input))
    if not items:
        print("no items in queue", file=sys.stderr)
        Path(args.output).write_text(
            json.dumps(
                {
                    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                    "news_assessments": [],
                    "errors": ["empty_queue"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return 1

    provider = args.provider or get_active_provider()
    if provider not in PROVIDERS:
        print(f"unknown provider {provider}, fallback to custom:lmstudio", file=sys.stderr)
        provider = "custom:lmstudio"

    batches = chunked(items, args.batch_size)
    results: list[dict] = []
    errors: list[dict] = []
    print(
        f"assessor: provider={provider} items={len(items)} "
        f"batches={len(batches)} batch_size={args.batch_size} "
        f"max_concurrent={args.max_concurrent}",
        file=sys.stderr,
    )

    with ThreadPoolExecutor(max_workers=args.max_concurrent) as pool:
        futures = {
            pool.submit(assess_batch, provider, idx, batch): idx
            for idx, batch in enumerate(batches)
        }
        for fut in as_completed(futures):
            res = fut.result()
            if res.get("ok"):
                results.extend(res.get("assessments") or [])
            else:
                errors.append(
                    {
                        "batch": res.get("batch"),
                        "error": res.get("error") or "parse_failed",
                        "raw_preview": res.get("raw_preview"),
                    }
                )

    out = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "active_provider": provider,
        "batch_size": args.batch_size,
        "max_concurrent_children": args.max_concurrent,
        "input_items": len(items),
        "batches": len(batches),
        "assessments_count": len(results),
        "news_assessments": results,
        "errors": errors,
    }
    try:
        from digest_assessment_rules import polish_assessments_payload  # noqa: WPS433

        out = polish_assessments_payload(out)
    except ImportError:
        pass
    Path(args.output).write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"assessor: assessments={len(results)} errors={len(errors)} -> {args.output}",
        file=sys.stderr,
    )
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
