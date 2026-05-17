#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Программный вызов Hermes delegate_task для конвейера дайджеста.

* Поднимает sys.path на hermes-agent, выставляет HERMES_HOME, load_dotenv.
* Создаёт один родительский AIAgent (как cron: LMStudio / config.yaml).
* Вызывает delegate_task(..., parent_agent=...) без участия LLM родителя.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
HERMES_HOME_ROOT = DIGEST_ROOT.parent
HERMES_AGENT_ROOT = HERMES_HOME_ROOT / "hermes-agent"

_parent_agent: Any = None


def _ensure_sys_path() -> None:
    ha = str(HERMES_AGENT_ROOT.resolve())
    if ha not in sys.path:
        sys.path.insert(0, ha)


def _compact_event(event: dict[str, Any], max_chars: int = 12000) -> dict[str, Any]:
    """Урезанное событие evidence для контекста субагентов (вкл. vector neighbors)."""
    vec = event.get("vector") or {}
    neighbors = vec.get("nearest_neighbors") or []
    if isinstance(neighbors, list) and len(neighbors) > 12:
        neighbors = neighbors[:12]
    slim = {
        "event_id": event.get("event_id"),
        "title": event.get("title"),
        "source_url": event.get("source_url"),
        "source_feed": event.get("source_feed"),
        "published_at": event.get("published_at"),
        "significance_1_10": event.get("significance_1_10"),
        "confidence": event.get("confidence"),
        "novelty": event.get("novelty"),
        "requires_verification": event.get("requires_verification"),
        "cluster_domains": event.get("cluster_domains"),
        "vector": {"nearest_neighbors": neighbors, "ok": vec.get("ok")},
    }
    raw = json.dumps(slim, ensure_ascii=False)
    if len(raw) > max_chars:
        slim["title"] = (slim.get("title") or "")[:500]
        slim["_truncated"] = True
    return slim


from digest_delegate_parse import parse_json_from_summary  # noqa: E402


def _payload_from_parsed(parsed: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        return {}
    payload = parsed.get("payload")
    return payload if isinstance(payload, dict) else {}


def _read_payload_from_item_files(item_dir: Path | None, role: str) -> dict[str, Any]:
    """Fallback: delegate иногда пишет JSON в event_out.json вместо summary."""
    if item_dir is None or not item_dir.is_dir():
        return {}
    candidates: list[Path] = []
    if role == "event_author":
        candidates = [
            item_dir / "stage_event_author.json",
            item_dir / "event_out.json",
        ]
    else:
        candidates = [item_dir / f"stage_{role}.json", item_dir / "event_out.json"]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(data, dict) and data.get("stage") == role and isinstance(data.get("payload"), dict):
            return data["payload"]
        payload = _payload_from_parsed(data if isinstance(data, dict) else {})
        if payload and _validate_role_payload(role, payload):
            return payload
    return {}


def _validate_role_payload(role: str, payload: dict[str, Any]) -> bool:
    if not isinstance(payload, dict) or not payload:
        return False
    if role == "event_author":
        citations = payload.get("citations")
        return bool(str(payload.get("title") or "").strip()) and isinstance(citations, list) and len(citations) > 0
    if role == "event_editor":
        return bool(str(payload.get("cleaned_text") or "").strip()) and bool(str(payload.get("style_profile") or "").strip())
    if role == "event_critic":
        return "approved" in payload
    if role == "event_analyst":
        try:
            sig = int(payload.get("significance_1_10", 0) or 0)
        except (TypeError, ValueError):
            return False
        try:
            conf = float(payload.get("confidence", -1) or -1)
        except (TypeError, ValueError):
            return False
        return 1 <= sig <= 10 and 0.0 <= conf <= 1.0 and bool(str(payload.get("novelty") or "").strip())
    return bool(payload)


def _role_stage_status(role: str, payload: dict[str, Any], delegate_status: str | None) -> str:
    if delegate_status in ("failed", "error"):
        return "error"
    return "ok" if _validate_role_payload(role, payload) else "error"


def reset_parent_agent() -> None:
    """Сброс кэша родителя (тесты / повторный прогон в одном процессе)."""
    global _parent_agent
    if _parent_agent is not None:
        try:
            if hasattr(_parent_agent, "close"):
                _parent_agent.close()
        except Exception:
            pass
    _parent_agent = None


def get_parent_agent() -> Any:
    """Ленивый singleton AIAgent для серии delegate_task по событиям."""
    global _parent_agent
    if _parent_agent is not None:
        return _parent_agent

    _ensure_sys_path()
    os.environ.setdefault("HERMES_HOME", str(HERMES_HOME_ROOT.resolve()))

    from dotenv import load_dotenv

    try:
        load_dotenv(str(HERMES_HOME_ROOT / ".env"), override=True, encoding="utf-8")
    except UnicodeDecodeError:
        load_dotenv(str(HERMES_HOME_ROOT / ".env"), override=True, encoding="latin-1")

    from hermes_constants import get_hermes_home, parse_reasoning_effort
    from hermes_cli.runtime_provider import resolve_runtime_provider, format_runtime_provider_error
    from hermes_cli.auth import AuthError
    from run_agent import AIAgent

    _hermes_home = get_hermes_home()
    _cfg: dict = {}
    try:
        import yaml

        p = _hermes_home / "config.yaml"
        if p.is_file():
            _cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        logger.warning("digest_hermes_delegation: config.yaml: %s", exc)

    model = os.getenv("HERMES_MODEL", "").strip()
    _model_cfg = _cfg.get("model", {})
    if not model:
        if isinstance(_model_cfg, str):
            model = _model_cfg
        elif isinstance(_model_cfg, dict):
            model = str(_model_cfg.get("default", "")).strip()

    effort = str((_cfg.get("agent") or {}).get("reasoning_effort", "")).strip()
    reasoning_config = parse_reasoning_effort(effort)
    max_iterations = int((_cfg.get("agent") or {}).get("max_turns") or _cfg.get("max_turns") or 8)
    pr = _cfg.get("provider_routing", {})
    fallback_model = _cfg.get("fallback_providers") or _cfg.get("fallback_model") or None

    try:
        runtime = resolve_runtime_provider(
            requested=os.getenv("HERMES_INFERENCE_PROVIDER"),
        )
    except AuthError as auth_exc:
        fb = _cfg.get("fallback_providers") or _cfg.get("fallback_model")
        fb_list = (fb if isinstance(fb, list) else [fb]) if fb else []
        runtime = None
        for entry in fb_list:
            if not isinstance(entry, dict):
                continue
            try:
                fb_kwargs = {"requested": entry.get("provider")}
                if entry.get("base_url"):
                    fb_kwargs["explicit_base_url"] = entry["base_url"]
                if entry.get("api_key"):
                    fb_kwargs["explicit_api_key"] = entry["api_key"]
                runtime = resolve_runtime_provider(**fb_kwargs)
                break
            except Exception:
                continue
        if runtime is None:
            raise RuntimeError(format_runtime_provider_error(auth_exc)) from auth_exc
    except Exception as exc:
        raise RuntimeError(format_runtime_provider_error(exc)) from exc

    credential_pool = None
    runtime_provider = str(runtime.get("provider") or "").strip().lower()
    if runtime_provider:
        try:
            from agent.credential_pool import load_pool

            pool = load_pool(runtime_provider)
            if pool is not None and pool.has_credentials():
                credential_pool = pool
        except Exception as exc:
            logger.debug("credential_pool: %s", exc)

    digest_toolsets = os.getenv("DIGEST_DELEGATION_PARENT_TOOLSETS", "").strip()
    if digest_toolsets:
        enabled = [x.strip() for x in digest_toolsets.split(",") if x.strip()]
    else:
        enabled = ["delegation", "web", "file", "browser", "skills"]

    session_id = f"digest_pipeline_{os.getpid()}"

    _parent_agent = AIAgent(
        model=model,
        api_key=runtime.get("api_key"),
        base_url=runtime.get("base_url"),
        provider=runtime.get("provider"),
        api_mode=runtime.get("api_mode"),
        acp_command=runtime.get("command"),
        acp_args=runtime.get("args"),
        max_iterations=max_iterations,
        reasoning_config=reasoning_config,
        prefill_messages=None,
        fallback_model=fallback_model,
        credential_pool=credential_pool,
        providers_allowed=pr.get("only"),
        providers_ignored=pr.get("ignore"),
        providers_order=pr.get("order"),
        provider_sort=pr.get("sort"),
        enabled_toolsets=enabled,
        disabled_toolsets=["cronjob", "messaging", "clarify"],
        quiet_mode=True,
        skip_context_files=True,
        load_soul_identity=True,
        skip_memory=True,
        platform="cron",
        session_id=session_id,
        session_db=None,
    )
    setattr(_parent_agent, "_delegate_depth", 0)
    logger.info("digest_hermes_delegation: parent AIAgent ready model=%s", model)
    return _parent_agent


def _use_delegate_profile_homes() -> bool:
    return os.environ.get("DIGEST_DELEGATE_PROFILE_HOMES", "").strip().lower() in ("1", "true", "yes", "on")


def _run_triple_profile_subprocesses(event: dict[str, Any], item_dir: Path) -> dict[str, dict[str, Any]]:
    """Три leaf-вызова в отдельных процессах с HERMES_HOME=profiles/<role>."""
    worker = SCRIPTS_DIR / "delegate_profile_worker.py"
    py = sys.executable
    ctx = json.dumps(_compact_event(event), ensure_ascii=False)
    path_note = str(item_dir / "event_in.json")
    profiles = ("infocollector", "infoanalyst", "infovalidator")
    specs: list[dict[str, Any]] = [
        {
            "goal": (
                "Роль infocollector: уточни факты по событию (заголовок, URL, лента). "
                "Используй web_search или browser при необходимости. "
                "Итог: одна строка JSON вида "
                '{"payload":{"title":"...","source_url":"...","source_feed":"...",'
                '"cluster_domains":[],"requires_verification":false}}'
            ),
            "context": f"Событие JSON:\n{ctx}\nФайл: {path_note}\n"
            "Поле vector.nearest_neighbors — сигналы похожести (embedding), не дублируй как новые факты.",
            "toolsets": ["web", "browser"],
        },
        {
            "goal": (
                "Роль infoanalyst: оцени значимость для военно-политической сводки (1–10), новизну, уверенность. "
                "Итог: одна строка JSON "
                '{"payload":{"thesis":"краткий тезис на русском","significance_1_10":N,'
                '"novelty":"new_event|significant_update","confidence":0.0-1.0}}'
            ),
            "context": f"Событие JSON:\n{ctx}\nУчитывай соседей embedding в vector при конфликтах дубликатов.",
            "toolsets": ["file", "web"],
        },
        {
            "goal": (
                "Роль infovalidator: проверь внутреннюю согласованность тезиса и URL. "
                'Итог: одна строка JSON {"payload":{"ok":true|false,"issues":[]}}'
            ),
            "context": ctx,
            "toolsets": ["file", "web"],
        },
    ]
    timeout_sec = int(os.environ.get("DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC", "1200"))

    def _one(idx: int, profile: str, params: dict[str, Any]) -> dict[str, Any]:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as handle:
            json.dump(params, handle, ensure_ascii=False)
            tmp = handle.name
        try:
            proc = subprocess.run(
                [py, str(worker), profile, tmp],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                cwd=str(HERMES_HOME_ROOT),
            )
            if proc.returncode != 0:
                return {
                    "task_index": idx,
                    "status": "failed",
                    "summary": "",
                    "error": (proc.stderr or proc.stdout or "subprocess_failed")[:4000],
                }
            raw = (proc.stdout or "").strip()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                return {"task_index": idx, "status": "failed", "summary": "", "error": "invalid_delegate_json"}
            if data.get("error"):
                return {"task_index": idx, "status": "failed", "summary": "", "error": str(data.get("error"))}
            results = data.get("results") or []
            if not results:
                return {"task_index": idx, "status": "failed", "summary": "", "error": "empty_results"}
            first = results[0]
            return {"task_index": idx, **first}
        finally:
            Path(tmp).unlink(missing_ok=True)

    merged: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(_one, i, profiles[i], specs[i]): i
            for i in range(3)
        }
        for fut in as_completed(futures):
            merged.append(fut.result())
    merged.sort(key=lambda r: int(r.get("task_index", 0)))
    return _map_stage_entries(merged, ("enrich", "analyze", "validate"), profiles)


def run_triple_delegation(event: dict[str, Any], item_dir: Path) -> dict[str, dict[str, Any]]:
    """Три leaf-субагента параллельно: enrich / analyze / validate."""
    if _use_delegate_profile_homes():
        try:
            return _run_triple_profile_subprocesses(event, item_dir)
        except Exception as exc:  # noqa: BLE001
            logger.warning("profile_home delegation failed, falling back to in-process: %s", exc)
    _ensure_sys_path()
    from tools.delegate_tool import delegate_task

    parent = get_parent_agent()
    ctx = json.dumps(_compact_event(event), ensure_ascii=False)
    path_note = str(item_dir / "event_in.json")

    tasks = [
        {
            "goal": (
                "Роль infocollector: уточни факты по событию (заголовок, URL, лента). "
                "Используй web_search или browser при необходимости. "
                "Итог: одна строка JSON вида "
                '{"payload":{"title":"...","source_url":"...","source_feed":"...",'
                '"cluster_domains":[],"requires_verification":false}}'
            ),
            "context": f"Событие JSON:\n{ctx}\nФайл: {path_note}\n"
            "Поле vector.nearest_neighbors — сигналы похожести (embedding), не дублируй как новые факты.",
            "toolsets": ["web", "browser"],
            "role": "leaf",
        },
        {
            "goal": (
                "Роль infoanalyst: оцени значимость для военно-политической сводки (1–10), новизну, уверенность. "
                "Итог: одна строка JSON "
                '{"payload":{"thesis":"краткий тезис на русском","significance_1_10":N,'
                '"novelty":"new_event|significant_update","confidence":0.0-1.0}}'
            ),
            "context": f"Событие JSON:\n{ctx}\nУчитывай соседей embedding в vector при конфликтах дубликатов.",
            "toolsets": ["file", "web"],
            "role": "leaf",
        },
        {
            "goal": (
                "Роль infovalidator: проверь внутреннюю согласованность тезиса и URL. "
                "Итог: одна строка JSON {\"payload\":{\"ok\":true|false,\"issues\":[]}}"
            ),
            "context": ctx,
            "toolsets": ["file", "web"],
            "role": "leaf",
        },
    ]

    raw = delegate_task(tasks=tasks, parent_agent=parent, role="leaf")
    data = json.loads(raw) if isinstance(raw, str) else {}
    if "error" in data and data.get("error"):
        raise RuntimeError(str(data.get("error")))

    results = data.get("results") or []
    results.sort(key=lambda r: r.get("task_index", 0))

    return _map_stage_entries(results, ("enrich", "analyze", "validate"), ("infocollector", "infoanalyst", "infovalidator"))


def _run_critique_profile_subprocess(event: dict[str, Any], stages: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Критик в процессе с HERMES_HOME=profiles/infovalidator (один delegate_task)."""
    worker = SCRIPTS_DIR / "delegate_profile_worker.py"
    py = sys.executable
    bundle = {
        "enrich": stages.get("enrich", {}).get("payload"),
        "analyze": stages.get("analyze", {}).get("payload"),
        "validate": stages.get("validate", {}).get("payload"),
    }
    ctx = json.dumps(bundle, ensure_ascii=False)[:14000]
    params = {
        "goal": (
            "Критик: проверь согласованность трёх JSON (enrich/analyze/validate). "
            "Ответ одной строкой JSON "
            '{"payload":{"approved":true|false,"notes":["..."]}}'
        ),
        "context": f"Событие:\n{json.dumps(_compact_event(event), ensure_ascii=False)}\nСтадии:\n{ctx}",
        "toolsets": ["file", "web"],
    }
    timeout_sec = int(os.environ.get("DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC", "1200"))
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump(params, handle, ensure_ascii=False)
        tmp = handle.name
    try:
        proc = subprocess.run(
            [py, str(worker), "infovalidator", tmp],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            cwd=str(HERMES_HOME_ROOT),
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "subprocess_failed")[:2000])
        raw = (proc.stdout or "").strip()
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"invalid_delegate_json:{exc}") from exc
        if data.get("error"):
            raise RuntimeError(str(data.get("error")))
        results = data.get("results") or []
        if not results:
            return {
                "stage": "critique",
                "status": "error",
                "profile": "infovalidator",
                "payload": {"approved": False, "notes": ["no_results"]},
            }
        summary = results[0].get("summary") or ""
        parsed = parse_json_from_summary(summary)
        payload = parsed.get("payload") if isinstance(parsed, dict) else parsed
        if not isinstance(payload, dict):
            payload = {"approved": False, "notes": ["parse_error"]}
        return {
            "stage": "critique",
            "status": "ok",
            "profile": "infovalidator",
            "payload": payload,
            "delegate_status": results[0].get("status"),
        }
    finally:
        Path(tmp).unlink(missing_ok=True)


def run_critique_delegation(
    event: dict[str, Any],
    stages: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Один субагент-критик по JSON трёх стадий."""
    if _use_delegate_profile_homes():
        try:
            return _run_critique_profile_subprocess(event, stages)
        except Exception as exc:  # noqa: BLE001
            logger.warning("critique profile subprocess failed, falling back to in-process: %s", exc)
    _ensure_sys_path()
    from tools.delegate_tool import delegate_task

    parent = get_parent_agent()
    bundle = {
        "enrich": stages.get("enrich", {}).get("payload"),
        "analyze": stages.get("analyze", {}).get("payload"),
        "validate": stages.get("validate", {}).get("payload"),
    }
    ctx = json.dumps(bundle, ensure_ascii=False)[:14000]

    raw = delegate_task(
        goal=(
            "Критик: проверь согласованность трёх JSON (enrich/analyze/validate). "
            "Ответ одной строкой JSON "
            '{"payload":{"approved":true|false,"notes":["..."]}}'
        ),
        context=f"Событие:\n{json.dumps(_compact_event(event), ensure_ascii=False)}\nСтадии:\n{ctx}",
        toolsets=["file", "web"],
        role="leaf",
        parent_agent=parent,
    )
    data = json.loads(raw) if isinstance(raw, str) else {}
    if "error" in data and data.get("error"):
        raise RuntimeError(str(data.get("error")))
    results = data.get("results") or []
    if not results:
        return {"stage": "critique", "status": "error", "profile": "infovalidator", "payload": {"approved": False, "notes": ["no_results"]}}
    summary = results[0].get("summary") or ""
    parsed = parse_json_from_summary(summary)
    payload = parsed.get("payload") if isinstance(parsed, dict) else parsed
    if not isinstance(payload, dict):
        payload = {"approved": False, "notes": ["parse_error"]}
    return {
        "stage": "critique",
        "status": "ok",
        "profile": "infovalidator",
        "payload": payload,
        "delegate_status": results[0].get("status"),
    }


def _map_stage_entries(results: list[dict[str, Any]], stage_names: tuple[str, ...], profiles: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for i, name in enumerate(stage_names):
        entry = results[i] if i < len(results) else {}
        status = entry.get("status", "")
        summary = entry.get("summary") or ""
        parsed = parse_json_from_summary(summary)
        payload = parsed.get("payload") if isinstance(parsed, dict) else {}
        if not isinstance(payload, dict):
            payload = {}
        ok = status in ("completed", "ok") and bool(payload)
        out[name] = {
            "stage": name,
            "status": "ok" if ok else "error",
            "profile": profiles[i],
            "payload": payload,
            "delegate_status": status,
            "summary_tail": summary[-800:],
        }
        if entry.get("error"):
            out[name]["error"] = entry.get("error")
    return out


def _run_single_delegate(
    goal: str,
    context: str,
    toolsets: list[str],
    role: str = "leaf",
    *,
    item_dir: Path | None = None,
    pipeline_role: str | None = None,
) -> dict[str, Any]:
    _ensure_sys_path()
    from tools.delegate_tool import delegate_task

    parent = get_parent_agent()
    raw = delegate_task(
        goal=goal,
        context=context,
        toolsets=toolsets,
        role=role,
        parent_agent=parent,
    )
    data = json.loads(raw) if isinstance(raw, str) else {}
    if data.get("error"):
        raise RuntimeError(str(data["error"]))
    results = data.get("results") or []
    if not results:
        raise RuntimeError("delegate_task returned empty results")
    first = results[0]
    summary = first.get("summary") or ""
    parsed = parse_json_from_summary(summary)
    payload = _payload_from_parsed(parsed)
    if pipeline_role and not _validate_role_payload(pipeline_role, payload):
        file_payload = _read_payload_from_item_files(item_dir, pipeline_role)
        if file_payload:
            payload = file_payload
    if not isinstance(payload, dict):
        payload = {}
    return {
        "delegate_status": first.get("status"),
        "payload": payload,
        "summary_tail": summary[-1000:],
        "raw_entry": first,
    }


def run_event_full_cascade(event: dict[str, Any], item_dir: Path, *, author_retry: bool = False) -> dict[str, dict[str, Any]]:
    """Полный strict-каскад события: author -> editor -> critic -> analyst."""
    compact = json.dumps(_compact_event(event), ensure_ascii=False)
    source_ref = str(item_dir / "event_in.json")
    base_ctx = f"Событие: {compact}\nФайл события: {source_ref}\n"
    author_goal = (
        "Ты eventAuthorAgent. Сформируй событие как JSON одной строкой: "
        '{"payload":{"title":"...","thesis":"...","source_url":"...","published_at":"...","citations":[{"source_url":"..."}]}}'
    )
    if author_retry:
        author_goal += (
            " ВАЖНО: верни ТОЛЬКО одну строку JSON в summary (без write_file). "
            "Обязательны непустые title и citations."
        )

    author = _run_single_delegate(
        goal=author_goal,
        context=base_ctx + "Правило: каждый факт должен иметь citation.",
        toolsets=["web", "file"],
        item_dir=item_dir,
        pipeline_role="event_author",
    )
    author_status = _role_stage_status("event_author", author["payload"], author.get("delegate_status"))
    author_out = {
        "stage": "event_author",
        "status": author_status,
        "profile": "AuthorAgent",
        **author,
    }
    if author_status != "ok":
        author_out["error_reason"] = "author_payload_invalid_or_empty"
        return {
            "event_author": author_out,
            "event_editor": {"stage": "event_editor", "status": "skipped", "profile": "StyleEditor", "payload": {}},
            "event_critic": {"stage": "event_critic", "status": "skipped", "profile": "ChiefEditor", "payload": {}},
            "event_analyst": {"stage": "event_analyst", "status": "skipped", "profile": "ScenarioAgent", "payload": {}},
        }

    editor = _run_single_delegate(
        goal=(
            "Ты eventEditorAgent. Отредактируй payload автора по style rules и верни JSON одной строкой "
            '{"payload":{"cleaned_text":"...","style_profile":"official_statement|media_analytic"}}'
        ),
        context=base_ctx + f"Вход автора: {json.dumps(author['payload'], ensure_ascii=False)}",
        toolsets=["file"],
        item_dir=item_dir,
        pipeline_role="event_editor",
    )
    critic = _run_single_delegate(
        goal=(
            "Ты eventCriticAgent. Проверь согласованность автора+редактора. Ответ JSON одной строкой "
            '{"payload":{"approved":true|false,"notes":["..."]}}'
        ),
        context=base_ctx + f"Автор: {json.dumps(author['payload'], ensure_ascii=False)}\nРедактор: {json.dumps(editor['payload'], ensure_ascii=False)}",
        toolsets=["file", "web"],
        item_dir=item_dir,
        pipeline_role="event_critic",
    )
    analyst = _run_single_delegate(
        goal=(
            "Ты eventAnalystAgent. Оцени significance_1_10, novelty, confidence и требует ли событие верификации. "
            "Ответ JSON одной строкой "
            '{"payload":{"significance_1_10":1-10,"novelty":"new_event|significant_update|no_novelty","confidence":0.0-1.0,"requires_verification":true|false}}'
        ),
        context=base_ctx + f"Критика: {json.dumps(critic['payload'], ensure_ascii=False)}\nСоседи embedding: {json.dumps((event.get('vector') or {}).get('nearest_neighbors') or [], ensure_ascii=False)}",
        toolsets=["file", "web"],
        item_dir=item_dir,
        pipeline_role="event_analyst",
    )

    out = {
        "event_author": author_out,
        "event_editor": {
            "stage": "event_editor",
            "status": _role_stage_status("event_editor", editor["payload"], editor.get("delegate_status")),
            "profile": "StyleEditor",
            **editor,
        },
        "event_critic": {
            "stage": "event_critic",
            "status": _role_stage_status("event_critic", critic["payload"], critic.get("delegate_status")),
            "profile": "ChiefEditor",
            **critic,
        },
        "event_analyst": {
            "stage": "event_analyst",
            "status": _role_stage_status("event_analyst", analyst["payload"], analyst.get("delegate_status")),
            "profile": "ScenarioAgent",
            **analyst,
        },
    }
    if out["event_critic"]["status"] == "ok" and not bool(critic["payload"].get("approved")):
        raise RuntimeError("event_critic rejected payload in strict mode")
    return out


def run_digest_full_cascade(mode: str, approved_events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Полный strict-каскад финального дайджеста: assembler -> editor -> critic -> analyst."""
    compact_events = json.dumps(approved_events[:25], ensure_ascii=False)[:24000]
    base_ctx = f"Режим: {mode}\nApproved events JSON: {compact_events}\n"

    assembler = _run_single_delegate(
        goal=(
            "Ты digestAssemblerAgent. Собери черновик дайджеста и верни JSON одной строкой "
            "{\"payload\":{\"digest_text\":\"...\",\"events_used\":[\"event_id\"],\"thesis\":\"...\"}}"
        ),
        context=base_ctx + "Используй только approved события.",
        toolsets=["file"],
    )
    editor = _run_single_delegate(
        goal=(
            "Ты digestEditorAgent. Отредактируй финальный текст. Ответ JSON одной строкой "
            "{\"payload\":{\"digest_text\":\"...\",\"editorial_notes\":\"...\"}}"
        ),
        context=base_ctx + f"Черновик: {json.dumps(assembler['payload'], ensure_ascii=False)}",
        toolsets=["file"],
    )
    critic = _run_single_delegate(
        goal=(
            "Ты digestCriticAgent. Дай вердикт качеству. Ответ JSON одной строкой "
            "{\"payload\":{\"approved\":true|false,\"notes\":[\"...\"]}}"
        ),
        context=base_ctx + f"Текст: {json.dumps(editor['payload'], ensure_ascii=False)}",
        toolsets=["file"],
    )
    analyst = _run_single_delegate(
        goal=(
            "Ты digestAnalystAgent. Подтверди фактологичность и выводы для интересов РФ. Ответ JSON одной строкой "
            "{\"payload\":{\"approved\":true|false,\"integrity_notes\":[\"...\"],\"rf_interest_conclusion\":\"...\"}}"
        ),
        context=base_ctx + f"Вердикт критика: {json.dumps(critic['payload'], ensure_ascii=False)}",
        toolsets=["file", "web"],
    )
    if not bool(critic["payload"].get("approved")):
        raise RuntimeError("digest_critic rejected final digest in strict mode")
    if not bool(analyst["payload"].get("approved", True)):
        raise RuntimeError("digest_analyst rejected final digest in strict mode")
    return {
        "digest_assembler": {"stage": "digest_assembler", "status": "ok", "profile": "AuthorAgent", **assembler},
        "digest_editor": {"stage": "digest_editor", "status": "ok", "profile": "StyleEditor", **editor},
        "digest_critic": {"stage": "digest_critic", "status": "ok", "profile": "ChiefEditor", **critic},
        "digest_analyst": {"stage": "digest_analyst", "status": "ok", "profile": "ScenarioAgent", **analyst},
    }
