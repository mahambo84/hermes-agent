#!/usr/bin/env python3
"""
assemble_topic_reaction.py — сборка текста «Международная реакция на событие».

* Читает perspectives.json, news_assessments, профиль topic_brief_full.
* LLM через direct chat (как assess_news_batched) с fallback на шаблон.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
PROMPT_FILE = DIGEST_ROOT / "prompts/topic_brief_reaction_prompt.txt"
DEFAULT_PROFILE = DIGEST_ROOT / "profiles/topic_brief_full.yaml"
ASSESSMENTS_FILE = DIGEST_ROOT / "runtime/news_assessments_latest.json"
DISPATCHER_STATE = DIGEST_ROOT / "runtime/model_dispatcher_state.json"

PROVIDERS = {
    "custom:lmstudio": ("http://192.168.2.107:1234/v1", "LMSTUDIO_API_KEY", "qwen/qwen3.5-9b"),
    "GigaChat": ("http://localhost:8080/v1", "GIGACHAT_API_KEY", "GigaChat"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "qwen/qwen3-vl-235b-a22b-thinking"),
}

if str(SCRIPTS_DIR) in sys.path:
    pass
else:
    sys.path.insert(0, str(SCRIPTS_DIR))


def get_active_provider() -> str:
    if DISPATCHER_STATE.exists():
        try:
            state = json.loads(DISPATCHER_STATE.read_text(encoding="utf-8"))
            return state.get("active_provider") or "custom:lmstudio"
        except Exception:  # noqa: BLE001
            pass
    return "custom:lmstudio"


def call_llm_chat(provider: str, prompt: str, timeout: int = 180) -> str:
    base_url, key_env, model = PROVIDERS[provider]
    api_key = os.environ.get(key_env, "lm-studio")
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.25,
            "max_tokens": 4096,
            "stream": False,
        }
    ).encode("utf-8")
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


def moscow_time_line() -> str:
    now = datetime.now(ZoneInfo("Europe/Moscow"))
    return now.strftime("%H.%M (мск)")


def build_material_blocks(perspectives: dict[str, Any]) -> str:
    lines: list[str] = []
    for pid, block in perspectives.items():
        lines.append(f"### {block.get('label', pid)}")
        if block.get("missing"):
            lines.append("_Не найдено достоверных источников за окно времени._")
        else:
            for it in block.get("items", []) or []:
                lines.append(f"- **{it.get('title', '')}**: {(it.get('summary') or '')[:400]}")
                for s in it.get("sources", []) or []:
                    lines.append(f"  · {s.get('class', '?')} · {s.get('name', '')} — {s.get('url', '')}")
        lines.append("")
    return "\n".join(lines)


def fallback_reaction_text(
    *,
    topic: str,
    time_window: str,
    geographic_focus: str,
    perspectives: dict[str, Any],
) -> str:
    header = f"Международная реакция на событие: {topic}"
    time_line = moscow_time_line()
    lines = [header, time_line, ""]
    lines.append(
        "Краткое резюме: по собранным источникам зафиксированы сигналы, требующие "
        "дополнительной верификации при ограниченном LLM-контуре."
    )
    lines.append("")
    for pid, block in perspectives.items():
        lines.append(f"**{block.get('label', pid)}**")
        if block.get("missing"):
            lines.append("Не найдено достоверных источников за окно времени.")
        else:
            for it in block.get("items", []) or []:
                lines.append(f"- {it.get('title', '')} — {(it.get('summary') or '')[:280]}")
        lines.append("")
    lines.append(
        "Значение для интересов Российской Федерации: требуется уточнение по первоисточникам "
        "перед выводами о масштабе международной реакции."
    )
    lines.append("")
    lines.append(
        "[EDITORIAL_NOTES] Сборка выполнена в degraded-режиме (LLM недоступен). "
        f"Окно: {time_window}, фокус: {geographic_focus}."
    )
    return "\n".join(lines)


def assemble_reaction(
    *,
    topic: str,
    time_window: str,
    geographic_focus: str,
    perspectives_path: Path,
    assessments_path: Path | None = None,
    profile_path: Path | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    perspectives = json.loads(perspectives_path.read_text(encoding="utf-8"))
    assessments_json = "{}"
    ap = assessments_path or ASSESSMENTS_FILE
    if ap.exists():
        assessments_json = ap.read_text(encoding="utf-8")[:8000]

    material_blocks = build_material_blocks(perspectives)
    tpl = PROMPT_FILE.read_text(encoding="utf-8") if PROMPT_FILE.is_file() else ""
    prompt = tpl.format(
        topic_query=topic,
        time_window=time_window,
        geographic_focus=geographic_focus,
        material_blocks=material_blocks[:14000],
        assessments_json=assessments_json,
    )

    text = ""
    llm_status = "skipped"
    if use_llm and os.environ.get("HERMES_TOPIC_ASSEMBLE_SKIP_LLM", "").strip() not in ("1", "true"):
        provider = get_active_provider()
        try:
            text = call_llm_chat(provider, prompt).strip()
            llm_status = "ok" if text else "empty"
        except (urllib.error.URLError, TimeoutError, Exception):  # noqa: BLE001
            llm_status = "degraded"

    # * Шаблон только при отсутствии текста или сбое LLM; короткий успешный ответ сохраняем.
    if not text or (len(text) < 200 and llm_status != "ok"):
        text = fallback_reaction_text(
            topic=topic,
            time_window=time_window,
            geographic_focus=geographic_focus,
            perspectives=perspectives,
        )
        if llm_status != "ok":
            llm_status = "fallback"

    if not text.startswith("Международная реакция"):
        text = f"Международная реакция на событие: {topic}\n{moscow_time_line()}\n\n{text}"

    return {
        "topic": topic,
        "time_window": time_window,
        "geographic_focus": geographic_focus,
        "llm_status": llm_status,
        "reaction_text": text,
        "generated_at_utc": datetime.now().isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--time-window", default="72h")
    parser.add_argument("--focus", default="global")
    parser.add_argument("--perspectives", required=True)
    parser.add_argument("--assessments", default=str(ASSESSMENTS_FILE))
    parser.add_argument("--profile", default=str(DEFAULT_PROFILE))
    parser.add_argument("--output", required=True, help="reaction.md")
    parser.add_argument("--meta-out", default=None, help="reaction_meta.json")
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args()

    result = assemble_reaction(
        topic=args.topic,
        time_window=args.time_window,
        geographic_focus=args.focus,
        perspectives_path=Path(args.perspectives),
        assessments_path=Path(args.assessments) if args.assessments else None,
        profile_path=Path(args.profile),
        use_llm=not args.no_llm,
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result["reaction_text"], encoding="utf-8")
    if args.meta_out:
        Path(args.meta_out).write_text(
            json.dumps({k: v for k, v in result.items() if k != "reaction_text"}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    print(json.dumps({"ok": True, "output": str(out), "llm_status": result["llm_status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())