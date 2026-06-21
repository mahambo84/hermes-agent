#!/usr/bin/env python3
"""Blocks-aware final proofreading pass (Vikhr) for the morning digest path.

Runs an independent, fully local proofreading pass over each region block's prose
(``digest_text``) in ``digest_blocks_latest.json`` using the dedicated LM Studio
model (Vikhr-Nemo-12B-Instruct-R). This is the region-blocks counterpart of
``final_redactor.py`` (which targets the monolithic bundle path): it reuses the
same model-swap, chat, deterministic post-pass and validation helpers, but edits
the region-block artifact in place so the published Telegram/email digest carries
the corrected text.

Model swap is performed once per pass: the qwen primary instances are unloaded to
free the single 12 GB GPU slot, Vikhr is loaded synchronously, every prose node is
proofread, then Vikhr is unloaded and the slot is left free (qwen JIT-reloads on
the next pipeline run).

Cloud providers are intentionally NOT used here: GigaChat refuses military-political
content. On any model failure or validation reject the original ``digest_text`` is
kept (never publish empty or degraded text).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# * Configuration roots (kept at top per project conventions).
ROOT = Path("/home/maksim/.hermes")
DIGEST_ROOT = ROOT / "digest"
SCRIPTS_DIR = DIGEST_ROOT / "scripts"
RUNTIME_DIR = DIGEST_ROOT / "runtime"

# * Make sibling digest scripts importable (mirrors final_redactor.py behaviour).
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

BLOCKS_FILE = RUNTIME_DIR / "digest_blocks_latest.json"
DEBUG_FILE = RUNTIME_DIR / "digest_blocks_redacted_debug_latest.json"

# * Per-block defaults; overridable via env without code change (feature flags).
DEFAULT_MIN_RATIO = 0.8
DEFAULT_MAX_CHARS = 6000
DEFAULT_MIN_CHARS = 200


def _truthy(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iter_prose_nodes(data: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str]]:
    """Yield (node, label) for every published prose node carrying ``digest_text``.

    Covers the intro overture, each region block, the tails block and the RF
    conclusion - exactly the parts the Telegram/email publisher emits as prose.
    """
    intro = data.get("intro_overture")
    if isinstance(intro, dict):
        yield intro, "Запевка"
    for block in data.get("blocks") or []:
        if isinstance(block, dict):
            yield block, str(block.get("label") or block.get("id") or "Блок")
    tails = data.get("tails_block")
    if isinstance(tails, dict):
        yield tails, str(tails.get("label") or "Прочее и выпавшие хвосты")
    rf = data.get("rf_conclusion")
    if isinstance(rf, dict):
        yield rf, "Заключение"


def _build_block_rules_system_prompt() -> str:
    """Compose a compact Russian rulebook scoped to a single region block."""
    try:
        from editorial_chain import _digest_editorial_checklist  # noqa: WPS433

        checklist = _digest_editorial_checklist()
    except Exception:  # noqa: BLE001
        checklist = ""

    hard_rules = (
        "Жёсткие запреты (severity=error): только русский язык, без английских/непереведённых "
        "вставок (MoU, unarmed и т.п.); без иероглифов (CJK); без самопиара Telegram-канала и "
        "@username; без сырых метаданных (status id, номера постов); без шаблонов вида «имеет "
        "значение для понимания» и «событие произошло… отражает эскалацию». "
        "Согласование рода и падежей обязательно."
    )
    naming = (
        "Имена: зарубежные персоны — И.Фамилия; Си Цзиньпин — полностью; "
        "В.Зеленский — только как «глава киевского режима В.Зеленский»; первое упоминание "
        "главы иностранного государства — должность + И.Фамилия."
    )
    return (
        "Ты — финальный КОРРЕКТОР одного регионального блока военно-политической сводки на "
        "русском языке. Ты выполняешь ВЫЧИТКУ одного блока, а НЕ пересказ и НЕ сокращение. "
        "Категорически запрещено сокращать, обобщать, удалять предложения и абзацы. "
        "Сохрани объём (длина итога — не менее 90% исходной), ВСЕ числа, проценты, даты, "
        "географические названия, имена и аббревиатуры. "
        "Разрешено только: исправлять грамматику, согласование рода и падежей, пунктуацию, "
        "регистр, стиль и связность; переводить случайные английские вставки на русский; "
        "устранять кириллично-латинские гибриды внутри слов (например, «Скаhill» → «Скахилл»). "
        "В блоке НЕТ заголовков, НЕТ списка ИСТОЧНИКОВ и НЕТ маркеров [N] — не добавляй их. "
        f"{hard_rules} {naming} "
        f"Чеклист редактора: {checklist} "
        "Верни ТОЛЬКО исправленный текст блока, без пояснений, без префиксов и без обёрток."
    )


def _build_user_prompt(label: str, text: str) -> str:
    return f"Региональный блок «{label}». Исходный текст для финальной вычитки:\n---\n{text}\n---"


def run_blocks_final_redactor() -> dict[str, Any]:
    """Proofread each region block's prose with Vikhr; edit the artifact in place."""
    if not _truthy("DIGEST_BLOCKS_FINAL_REDACTOR", "1"):
        return {"status": "skipped", "reason": "DIGEST_BLOCKS_FINAL_REDACTOR disabled"}

    # * Reuse the monolith-path helpers: identical model-swap / chat / validation.
    from final_redactor import (  # noqa: WPS433
        _chat,
        _deterministic_postpass,
        _ensure_loaded,
        _load_config,
        _loaded_llm_instances,
        _unload_instance,
        _validate,
    )

    cfg = _load_config()
    if not cfg.get("enabled", False):
        return {"status": "skipped", "reason": "final_redactor disabled in config"}
    if not BLOCKS_FILE.is_file():
        return {"status": "error", "reason": "missing digest_blocks_latest.json"}

    data = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))
    if str(data.get("status") or "").lower() not in ("ok", "degraded"):
        return {"status": "skipped", "reason": f"blocks status={data.get('status')}"}

    base_url = str(cfg.get("base_url") or "http://192.168.2.107:1234/v1")
    mgmt_url = str(cfg.get("management_base_url") or "")
    timeout = int(cfg.get("timeout_sec") or 180)
    max_chars = int(cfg.get("max_chars") or DEFAULT_MAX_CHARS)
    temperature = float(cfg.get("temperature") if cfg.get("temperature") is not None else 0.2)
    vikhr_id = str(cfg.get("model") or "")
    manage_swap = bool(cfg.get("manage_model_swap", True))
    load_timeout = int(cfg.get("load_timeout_sec") or 180)
    deterministic = bool(cfg.get("deterministic_postpass", True))
    min_ratio = _env_float("DIGEST_BLOCKS_FINAL_REDACTOR_MIN_RATIO", DEFAULT_MIN_RATIO)
    min_chars = _env_int("DIGEST_BLOCKS_FINAL_REDACTOR_MIN_CHARS", DEFAULT_MIN_CHARS)

    if not vikhr_id:
        return {"status": "error", "reason": "empty model id in config"}

    nodes = [(n, lbl) for (n, lbl) in _iter_prose_nodes(data) if str(n.get("digest_text") or "").strip()]
    llm_nodes = [(n, lbl) for (n, lbl) in nodes if len(str(n.get("digest_text") or "")) >= min_chars]

    system = _build_block_rules_system_prompt()
    stage_log: list[dict[str, Any]] = []
    loaded_ok = False
    swapped_models: set[str] = set()

    # ! Model swap once per pass: free the GPU slot (unload non-Vikhr LLMs, i.e. qwen),
    # ! then synchronously load Vikhr. JIT auto-load is unreliable under concurrent loads.
    if llm_nodes:
        if manage_swap:
            loaded = _loaded_llm_instances(mgmt_url)
            for key, instances in loaded.items():
                if key == vikhr_id:
                    continue
                for instance_id in instances:
                    _unload_instance(mgmt_url, instance_id)
            loaded_ok = _ensure_loaded(mgmt_url, vikhr_id, load_timeout)
            if loaded_ok:
                swapped_models.add(vikhr_id)
        else:
            loaded_ok = True  # * rely on JIT auto-load when swap management is disabled

    accepted_count = 0
    for node, label in nodes:
        before = str(node.get("digest_text") or "").strip()
        entry: dict[str, Any] = {"label": label, "chars_before": len(before)}

        if len(before) < min_chars:
            after = _deterministic_postpass(before) if deterministic else before
            node["digest_text"] = after
            entry.update({"skipped_llm": "below_min_chars", "chars_after": len(after)})
            stage_log.append(entry)
            continue

        if not loaded_ok:
            entry.update({"error": "model_not_loaded", "fallback": "original"})
            stage_log.append(entry)
            continue

        user = _build_user_prompt(label, before)
        try:
            out = _chat(base_url, vikhr_id, system, user, timeout, temperature=temperature)
        except Exception as exc:  # noqa: BLE001
            node["digest_text"] = _deterministic_postpass(before) if deterministic else before
            entry.update({"error": str(exc)[:200], "fallback": "original"})
            stage_log.append(entry)
            continue

        if deterministic:
            out = _deterministic_postpass(out)
        # * draft={} disables title/[N] checks irrelevant to a single block; numbers,
        # * language and min-ratio guards remain active.
        ok, alerts = _validate(before, out, {}, max_chars, min_ratio)
        entry.update({"accepted": ok, "alerts": alerts, "chars_after_model": len(out or "")})
        if ok:
            node["digest_text"] = out.strip()
            node["final_redactor_meta"] = {"model": vikhr_id, "accepted": True, "alerts": alerts}
            accepted_count += 1
        else:
            node["digest_text"] = _deterministic_postpass(before) if deterministic else before
            node["final_redactor_meta"] = {"model": vikhr_id, "accepted": False, "alerts": alerts}
            entry["fallback"] = "original"
        entry["chars_after"] = len(str(node.get("digest_text") or ""))
        stage_log.append(entry)

    # ! Swap cleanup: unload Vikhr, leave the slot free (qwen JIT-reloads later).
    if manage_swap and swapped_models:
        loaded = _loaded_llm_instances(mgmt_url)
        for model_id in swapped_models:
            for instance_id in loaded.get(model_id, []):
                _unload_instance(mgmt_url, instance_id)

    data["final_redactor_pass_at_utc"] = _utc_now()
    BLOCKS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "status": "ok",
        "model": vikhr_id,
        "nodes_total": len(nodes),
        "nodes_llm": len(llm_nodes),
        "accepted": accepted_count,
        "stages": stage_log,
        "generated_at_utc": _utc_now(),
    }
    DEBUG_FILE.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    args = parser.parse_args()
    _ = args.mode  # * mode kept for CLI symmetry with sibling stages
    try:
        summary = run_blocks_final_redactor()
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": summary.get("status"),
                "accepted": summary.get("accepted"),
                "nodes_llm": summary.get("nodes_llm"),
                "model": summary.get("model"),
                "reason": summary.get("reason"),
            },
            ensure_ascii=False,
        )
    )
    return 0 if summary.get("status") in ("ok", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
