#!/usr/bin/env python3
"""Local final proofreading stage for the military-political digest.

Runs an independent, fully local pass over the would-be published digest text
using a dedicated LM Studio model (Vikhr-Nemo-12B-Instruct-R). The full digest
style rule set is enforced in three layers:
  1. Rules summary injected into the model prompt.
  2. Deterministic post-pass (terminology + style replacements) after the model.
  3. Validation (language, length, citations, reject patterns) before acceptance.

The result is written to ``digest_redacted_latest.json`` and consumed
preferentially by ``digest_telegram_bundle.py``.

Cloud providers are intentionally NOT used here: GigaChat refuses
military-political content. The fallback chain is fully local and configurable
(default ``vikhr -> original``); the qwen primary is excluded because it is a
reasoning model returning empty content and is kept busy by the rest of the
pipeline. Model swap is explicit: native synchronous load of Vikhr (JIT auto-load
is cancelled by concurrent loads on the shared host), then unload by instance id.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

import yaml

# * Configuration roots (kept at top per project conventions).
ROOT = Path("/home/maksim/.hermes")
DIGEST_ROOT = ROOT / "digest"
SCRIPTS_DIR = DIGEST_ROOT / "scripts"
RUNTIME_DIR = DIGEST_ROOT / "runtime"
CONFIG_PATH = ROOT / "config.yaml"

# * Make sibling digest scripts importable (mirrors assess_news_batched.py behaviour).
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
ASSESSMENTS_FILE = RUNTIME_DIR / "news_assessments_latest.json"
EDITORIAL_FILE = RUNTIME_DIR / "editorial_chain_latest.json"
ASSEMBLED_FILE = RUNTIME_DIR / "digest_assembled_latest.json"
OUT_FILE = RUNTIME_DIR / "digest_redacted_latest.json"
DEBUG_FILE = RUNTIME_DIR / "digest_redacted_debug_latest.json"

# ! Refusal / meta-answer detector (matched near the answer start).
REFUSAL_RE = re.compile(
    r"(не могу|не имею возможн|не буду|обратитесь к|как (?:ии|искусственн|языков)|"
    r"cannot assist|can'?t help|i'?m sorry|as an ai)",
    re.IGNORECASE,
)

DEFAULT_TIMEOUT_S = 180
DEFAULT_MAX_CHARS = 10000
DEFAULT_MIN_RATIO = 0.6
MAX_OUTPUT_TOKENS = 6000


def _load_config() -> dict[str, Any]:
    """Read digest_pipeline.final_redactor section from config.yaml."""
    try:
        doc = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: cannot read config: {exc}", file=sys.stderr)
        return {}
    dp = doc.get("digest_pipeline") or {}
    fr = dp.get("final_redactor") or {}
    return fr if isinstance(fr, dict) else {}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _candidate_text(
    draft: dict[str, Any],
    assessments: dict[str, Any],
    editorial: dict[str, Any],
    assembled: dict[str, Any],
) -> str:
    """Reconstruct the exact text the Telegram bundle would publish.

    Reuses bundle._build_main_text so the proofread input matches the output
    structure precisely (header, body, conclusion).
    """
    try:
        from digest_telegram_bundle import _build_main_text  # noqa: WPS433

        return (_build_main_text(draft, assessments, editorial, assembled) or "").strip()
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: bundle import failed ({exc}); using draft body", file=sys.stderr)
        parts = [
            str(draft.get("title") or "Военно-политическая сводка").strip(),
            str(draft.get("main_thesis") or "").strip(),
            str(draft.get("rf_conclusion") or "").strip(),
        ]
        return "\n\n".join(p for p in parts if p).strip()


def _build_rules_system_prompt() -> str:
    """Compose a compact Russian rulebook for the proofreading model."""
    try:
        from editorial_chain import _digest_editorial_checklist  # noqa: WPS433

        checklist = _digest_editorial_checklist()
    except Exception:  # noqa: BLE001
        checklist = ""

    hard_rules = (
        "Жёсткие запреты (severity=error): только русский язык, без английских/непереведённых "
        "вставок (MoU, unarmed и т.п.); без иероглифов (CJK); без самопиара Telegram-канала и "
        "@username; без сырых метаданных (status id, номера постов, хром сайта RT); без шаблонов "
        "вида «имеет значение для понимания» и «событие произошло… отражает эскалацию». "
        "Согласование рода и падежей обязательно."
    )
    naming = (
        "Имена: зарубежные персоны — И.Фамилия; Си Цзиньпин — полностью; "
        "В.Зеленский — только как «глава киевского режима В.Зеленский»; первое упоминание "
        "главы иностранного государства — должность + И.Фамилия."
    )
    return (
        "Ты — финальный КОРРЕКТОР военно-политической сводки на русском языке. "
        "Ты выполняешь ВЫЧИТКУ, а НЕ пересказ и НЕ сокращение. "
        "Категорически запрещено сокращать, обобщать, удалять предложения, пункты, абзацы. "
        "Сохрани объём текста (длина итога — не менее 95% исходной), ВСЕ числа, проценты, "
        "даты, географические названия, имена и цитаты в квадратных скобках [N]. "
        "Разрешено только: исправлять грамматику, согласование, пунктуацию, стиль и связность, "
        "заменять терминологию по правилам. Каждое предложение исходника должно остаться в ответе. "
        "СТРОГО сохрани порядок региональных блоков (Европа, Украина, Ближний Восток), заголовок, "
        "строку даты/времени и список ИСТОЧНИКОВ без изменений. Не добавляй новых событий и разделов. "
        f"{hard_rules} {naming} "
        f"Чеклист редактора: {checklist} "
        "Верни ТОЛЬКО исправленный текст сводки целиком, без пояснений, без префиксов и без обёрток."
    )


def _chat(
    base_url: str,
    model: str,
    system: str,
    user: str,
    timeout: int,
    max_tokens: int = MAX_OUTPUT_TOKENS,
    temperature: float = 0.2,
) -> str:
    """Single OpenAI-compatible chat call to LM Studio."""
    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": user})
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    try:
        from lmstudio_chat import lmstudio_chat_payload_extras  # noqa: WPS433

        body.update(lmstudio_chat_payload_extras())
    except ImportError:
        pass
    api_key = os.environ.get("LMSTUDIO_API_KEY", "lm-studio")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        payload = json.loads(resp.read().decode("utf-8"))
    return ((payload.get("choices") or [{}])[0].get("message") or {}).get("content", "") or ""


def _loaded_llm_instances(management_base_url: str) -> dict[str, list[str]]:
    """Return {model_key: [instance_id, ...]} for currently loaded LLMs.

    LM Studio keeps multiple models resident at once (no auto-evict), so the
    swap is managed explicitly: load on demand via the chat JIT path, then
    unload the redactor model by instance id afterwards.
    """
    if not management_base_url:
        return {}
    try:
        req = urllib.request.Request(f"{management_base_url.rstrip('/')}/models", method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            doc = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: cannot list loaded models ({exc})", file=sys.stderr)
        return {}
    out: dict[str, list[str]] = {}
    for model in doc.get("models", []) or []:
        if model.get("type") != "llm":
            continue
        inst = [str(i.get("id")) for i in (model.get("loaded_instances") or []) if i.get("id")]
        if inst:
            out[str(model.get("key"))] = inst
    return out


def _ensure_loaded(management_base_url: str, model_id: str, timeout: int = 180) -> bool:
    """Synchronously load a model via native REST (POST /models/load).

    LM Studio's JIT auto-load (triggered by the chat call) is unreliable on this
    shared host: a concurrent qwen load from another consumer cancels it
    ("Operation canceled"). The native load endpoint is synchronous and robust.
    """
    if not management_base_url:
        return False
    # * Idempotent: /models/load returns 500 for an already-resident instance.
    if model_id in _loaded_llm_instances(management_base_url):
        return True
    try:
        req = urllib.request.Request(
            f"{management_base_url.rstrip('/')}/models/load",
            data=json.dumps({"model": model_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            doc = json.loads(resp.read().decode("utf-8"))
        if isinstance(doc, dict) and doc.get("error"):
            print(f"final_redactor: load error for {model_id}: {doc['error']}", file=sys.stderr)
            return False
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: native load of {model_id} failed ({exc})", file=sys.stderr)
        return False


def _unload_instance(management_base_url: str, instance_id: str, timeout: int = 30) -> bool:
    """Free a loaded model instance via native REST (POST /models/unload)."""
    if not management_base_url or not instance_id:
        return False
    try:
        req = urllib.request.Request(
            f"{management_base_url.rstrip('/')}/models/unload",
            data=json.dumps({"instance_id": instance_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout):  # noqa: S310
            return True
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: unload of {instance_id} failed ({exc})", file=sys.stderr)
        return False


def _deterministic_postpass(text: str) -> str:
    """Apply terminology + style replacements regardless of the model output."""
    out = text or ""
    try:
        from digest_rules_registry import (  # noqa: WPS433
            apply_style_replace_rules,
            apply_terminology_replacements,
        )

        out = apply_terminology_replacements(out)
        out = apply_style_replace_rules(out)
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: post-pass skipped ({exc})", file=sys.stderr)
    return out


def _validate(
    text_in: str,
    text_out: str,
    draft: dict[str, Any],
    max_chars: int,
    min_ratio: float,
) -> tuple[bool, list[str]]:
    """Return (accepted, alerts). Blocking alerts reject the model output."""
    alerts: list[str] = []
    out = (text_out or "").strip()
    if not out:
        return False, ["empty"]

    if REFUSAL_RE.search(out[:400]):
        alerts.append("refusal")
    if len(out) < int(min_ratio * max(1, len(text_in))):
        alerts.append("too_short")
    if len(out) > max_chars:
        alerts.append("over_max_chars")

    try:
        from digest_language_guard import language_quality_report  # noqa: WPS433

        if not language_quality_report(out).get("language_ok"):
            alerts.append("language")
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: language guard unavailable ({exc})", file=sys.stderr)

    title = str(draft.get("title") or "").strip()
    if title and title in (text_in or "") and title not in out:
        alerts.append("title_lost")

    cin = len(re.findall(r"\[\d+\]", text_in or ""))
    cout = len(re.findall(r"\[\d+\]", out))
    if cin and cout < cin:
        alerts.append("citations_lost")

    # * Numeric-preservation guard on DISTINCT numbers (casualty figures, percentages,
    # * dates). Duplicate occurrences may legitimately collapse, so compare sets.
    nin = set(re.findall(r"\d+", text_in or ""))
    nout = set(re.findall(r"\d+", out))
    if nin and len(nin & nout) < 0.8 * len(nin):
        alerts.append("numbers_lost")

    # * Global hard reject patterns (severity=error, regions includes "*").
    try:
        from digest_rules_registry import paragraph_reject_patterns  # noqa: WPS433

        for rule in paragraph_reject_patterns():
            if rule.get("severity") != "error":
                continue
            if "*" not in rule.get("regions", []):
                continue
            if rule["regex"].search(out):
                alerts.append(f"reject:{rule.get('id')}")
    except Exception as exc:  # noqa: BLE001
        print(f"final_redactor: reject-pattern check skipped ({exc})", file=sys.stderr)

    blocking = {"empty", "refusal", "too_short", "over_max_chars", "language", "title_lost", "citations_lost", "numbers_lost"}
    accepted = not any(a in blocking or a.startswith("reject:") for a in alerts)
    return accepted, alerts


def _resolve_model_id(alias: str, vikhr_id: str, primary_id: str) -> str | None:
    """Map a fallback_chain alias to a concrete LM Studio model id."""
    a = (alias or "").strip().lower()
    if a == "original":
        return None
    if a == "vikhr":
        return vikhr_id
    if a in ("qwen_primary", "qwen3.5-9b", "primary"):
        return primary_id
    return alias  # treat as a literal model id


def run(mode: str, dry_run: bool, in_path: str | None, out_path: str | None) -> int:
    cfg = _load_config()
    if not cfg.get("enabled", False):
        print(json.dumps({"status": "skipped", "reason": "disabled"}, ensure_ascii=False))
        return 0

    draft = _load_json(DRAFT_FILE)
    assessments = _load_json(ASSESSMENTS_FILE)
    editorial = _load_json(EDITORIAL_FILE)
    assembled = _load_json(ASSEMBLED_FILE)

    # ! Remove our previous output first: _build_main_text prefers the redacted
    # ! file, so leaving it would make the candidate our own prior result.
    if not out_path:
        OUT_FILE.unlink(missing_ok=True)

    if in_path:
        candidate = Path(in_path).read_text(encoding="utf-8").strip()
    else:
        candidate = _candidate_text(draft, assessments, editorial, assembled)

    if not candidate:
        print(json.dumps({"status": "error", "reason": "missing_input_text"}, ensure_ascii=False))
        return 2

    base_url = str(cfg.get("base_url") or "http://192.168.2.107:1234/v1")
    mgmt_url = str(cfg.get("management_base_url") or "")
    timeout = int(cfg.get("timeout_sec") or DEFAULT_TIMEOUT_S)
    max_chars = int(cfg.get("max_chars") or DEFAULT_MAX_CHARS)
    min_ratio = float(cfg.get("min_output_ratio") or DEFAULT_MIN_RATIO)
    temperature = float(cfg.get("temperature") if cfg.get("temperature") is not None else 0.2)
    vikhr_id = str(cfg.get("model") or "")
    # * Empty/null => leave slot free after the pass (no forced primary reload).
    primary_id = str(cfg.get("restore_primary_after") or "")
    manage_swap = bool(cfg.get("manage_model_swap", True))
    load_timeout = int(cfg.get("load_timeout_sec") or 180)
    chain = cfg.get("fallback_chain") or ["vikhr", "original"]

    system = _build_rules_system_prompt()
    user = f"Исходный текст сводки для финальной вычитки:\n---\n{candidate}\n---"

    stage_log: list[dict[str, Any]] = []
    chosen_text = candidate
    model_used = "original"
    accepted = False
    used_non_primary: set[str] = set()

    if dry_run:
        # ! Dry-run: no network. Validate candidate through post-pass only.
        stage_log.append({"alias": "dry-run", "note": "no network call"})
    else:
        for alias in chain:
            model_id = _resolve_model_id(alias, vikhr_id, primary_id)
            if model_id is None:
                stage_log.append({"alias": "original", "accepted": False})
                break
            if not model_id:
                stage_log.append({"alias": alias, "error": "empty_model_id"})
                continue
            if model_id != primary_id:
                used_non_primary.add(model_id)
            # * Explicit synchronous load (JIT auto-load is cancelled by concurrent loads).
            if manage_swap and not _ensure_loaded(mgmt_url, model_id, load_timeout):
                stage_log.append({"alias": alias, "model": model_id, "error": "load_failed"})
                continue
            try:
                out = _chat(base_url, model_id, system, user, timeout, temperature=temperature)
            except Exception as exc:  # noqa: BLE001
                stage_log.append({"alias": alias, "model": model_id, "error": str(exc)})
                continue
            ok, alerts = _validate(candidate, out, draft, max_chars, min_ratio)
            stage_log.append(
                {"alias": alias, "model": model_id, "accepted": ok, "alerts": alerts, "chars": len(out), "out": out}
            )
            if ok:
                chosen_text = out.strip()
                model_used = alias
                accepted = True
                break

    # * Deterministic post-pass is applied to the chosen text in all cases.
    if cfg.get("deterministic_postpass", True):
        chosen_text = _deterministic_postpass(chosen_text)

    final_text = chosen_text.strip()

    # * Swap cleanup: unload redactor model(s), keep the primary resident.
    if not dry_run and manage_swap and used_non_primary:
        loaded = _loaded_llm_instances(mgmt_url)
        for model_id in used_non_primary:
            for instance_id in loaded.get(model_id, []):
                _unload_instance(mgmt_url, instance_id)
        # * Optional restore: only when explicitly configured. With idle TTL enabled we prefer
        # * to leave the slot free so the GPU is released during long idle (qwen JIT-reloads later).
        if primary_id and primary_id not in loaded:
            _ensure_loaded(mgmt_url, primary_id, load_timeout)

    result = {
        "accepted": accepted,
        "model_used": model_used,
        "final_text": final_text,
        "char_count": len(final_text),
        "source_generated_at": draft.get("generated_at_utc"),
        "mode": mode,
        "dry_run": dry_run,
    }
    debug = dict(result)
    debug["stage_log"] = stage_log
    debug["candidate_char_count"] = len(candidate)

    target = Path(out_path) if out_path else OUT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    DEBUG_FILE.write_text(json.dumps(debug, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {"status": "ok", "accepted": accepted, "model_used": model_used, "chars": len(final_text)},
            ensure_ascii=False,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument("--dry-run", action="store_true", help="Do not call the network; validate candidate only")
    parser.add_argument("--input", default=None, help="Read candidate text from this file instead of runtime artifacts")
    parser.add_argument("--output", default=None, help="Write redacted JSON to this path instead of the default")
    args = parser.parse_args()
    try:
        return run(args.mode, args.dry_run, args.input, args.output)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
