"""
topic_brief_run.py — оркестратор тематической сводки (K4).

* Принимает запрос пользователя (тема, окно времени, география, получатели).
* Создаёт `DigestPipeline` с профилем `topic_brief.yaml`, переопределяя
  `topic_filter` ключевыми словами.
* На стадии `collect` фильтрует материалы по теме (semantic + keywords).
* Запускает multi-perspective subagent.
* Реюзает Honcho-память (опционально), записывая итог в сессию
  `topic-brief-<slug>`.
* Возвращает summary text + email-flag для последующей доставки.

Public API: `run_topic_brief(topic, recipient_chat_id=None, recipients_email=None)`.

CLI:
    python topic_brief_run.py --topic "..." --recipients a@b.com,c@d.com
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("hermes.topic_brief")

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
ENGINE_PROFILE = DIGEST_ROOT / "profiles/topic_brief.yaml"
RUNTIME_DIR = DIGEST_ROOT / "runtime/topic_brief"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Zа-яА-Я0-9]+", "-", text.strip().lower())
    return slug[:60].strip("-") or "topic"


def _load_clusters() -> list[dict]:
    candidates = [
        DIGEST_ROOT / "runtime/clusters.json",
        DIGEST_ROOT / "runtime/news_assessments.json",
    ]
    for path in candidates:
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data.get("clusters") or data.get("items") or []
                if isinstance(data, list):
                    return data
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to parse %s: %s", path, exc)
    return []


def _push_to_honcho(topic: str, summary: str) -> bool:
    """Записывает summary в Honcho-сессию `topic-brief-<slug>`.

    * Используется для реюза истории при повторных запросах пользователя
      по близкой теме (semantic-cache в LLM-промптах верхнего уровня).
    """
    try:
        from honcho import Honcho  # type: ignore
    except Exception as exc:  # noqa: BLE001
        logger.info("Honcho SDK unavailable: %s", exc)
        return False
    slug = _slugify(topic)
    base_url = os.environ.get("HONCHO_BASE_URL", "http://localhost:8000")
    api_key = os.environ.get("HONCHO_API_KEY", "honcho_local_dev")
    workspace = os.environ.get("HONCHO_WORKSPACE", "hermes")
    ai_peer = os.environ.get("HONCHO_AI_PEER", "hermes")
    try:
        client = Honcho(base_url=base_url, api_key=api_key, workspace_id=workspace)
        peer = client.peer(ai_peer)
        session = client.session(f"topic-brief-{slug}")
        session.add_messages([
            peer.message(f"topic_brief topic={topic[:200]}"),
            peer.message(summary[:4000]),
        ])
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Honcho push failed: %s", exc)
        return False


def _send_email(summary: str, topic: str, recipients: list[str]) -> bool:
    """Отправка через `email_outbox` + `email_repro.build_mime` (retry/fallback)."""
    if not recipients:
        return False
    try:
        sys.path.insert(0, str(DIGEST_ROOT / "scripts"))
        from email_repro import build_mime  # type: ignore
        from email_outbox import drain, enqueue  # type: ignore
    except Exception as exc:  # noqa: BLE001
        logger.warning("email_outbox unavailable: %s", exc)
        return False

    env_path = Path("/home/maksim/.hermes/.env")
    env: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.strip().startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    draft = {"subject": f"Hermes topic-brief: {topic[:80]}", "body_text": summary}

    ok_any = False
    for r in recipients:
        try:
            mime_msg = build_mime(env, draft, r)
            tmp = RUNTIME_DIR / f"_email_{_slugify(topic)}_{_slugify(r)}.eml"
            tmp.write_bytes(bytes(mime_msg))
            enqueue(tmp, recipient=r, subject=f"topic-brief: {topic[:80]}", job_id=_slugify(topic))
            tmp.unlink(missing_ok=True)
            ok_any = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("enqueue %s failed: %s", r, exc)
    try:
        drain()
    except Exception as exc:  # noqa: BLE001
        logger.warning("drain failed: %s", exc)
    return ok_any


def run_topic_brief(
    *,
    topic: str,
    time_window: str = "24h",
    geographic_focus: str = "global",
    recipient_chat_id: str | None = None,
    recipients_email: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Executes topic-brief end-to-end and returns dict with summary/meta."""
    sys.path.insert(0, str(DIGEST_ROOT.parent))
    from digest.engine.pipeline import DigestPipeline  # type: ignore

    overrides: dict[str, Any] = {
        "topic_filter": {
            "query": topic,
            "keywords": [w for w in re.split(r"\W+", topic) if len(w) > 2][:12],
            "semantic": True,
        },
        "time_window": time_window,
        "geographic_focus": geographic_focus,
    }
    if recipients_email:
        overrides["recipients"] = recipients_email

    pipeline = DigestPipeline.from_yaml(str(ENGINE_PROFILE), overrides=overrides)
    started = datetime.now(timezone.utc)
    if dry_run:
        result = {"ok": True, "stages": [], "dry_run": True}
    else:
        result = pipeline.run(skip_stages=["deliver"])

    clusters = _load_clusters()
    perspectives_path = RUNTIME_DIR / f"{_slugify(topic)}_perspectives.json"
    try:
        clusters_path = RUNTIME_DIR / f"{_slugify(topic)}_clusters.json"
        clusters_path.write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                str(DIGEST_ROOT / "scripts/perspective_subagent.py"),
                "--clusters",
                str(clusters_path),
                "--profile",
                str(ENGINE_PROFILE),
                "--out",
                str(perspectives_path),
            ],
            check=False,
            timeout=120,
            capture_output=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("perspective_subagent failed: %s", exc)

    perspectives = {}
    if perspectives_path.exists():
        try:
            perspectives = json.loads(perspectives_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            perspectives = {}

    digest_path = DIGEST_ROOT / "runtime/digest_latest.md"
    summary = ""
    if digest_path.exists():
        summary = digest_path.read_text(encoding="utf-8")
    if not summary and perspectives:
        # ! Fallback summary из perspectives, если LLM-stage пропущен.
        lines = [f"# Topic brief: {topic}", "", f"Окно: {time_window}, фокус: {geographic_focus}", ""]
        for pid, block in perspectives.items():
            lines.append(f"## {block.get('label', pid)}")
            if block.get("missing"):
                lines.append("_Не найдено достоверных источников за окно времени._")
            else:
                for it in block.get("items", []):
                    lines.append(f"- **{it.get('title', '')}** — {it.get('summary', '')[:300]}")
                    for s in it.get("sources", []) or []:
                        lines.append(f"  · {s.get('class', '?')} · {s.get('name', '')} — {s.get('url', '')}")
            lines.append("")
        summary = "\n".join(lines)

    email_sent = False
    if recipients_email and summary:
        email_sent = _send_email(summary, topic, recipients_email)
    if summary:
        _push_to_honcho(topic, summary)

    out = {
        "ok": result.get("ok", False),
        "topic": topic,
        "time_window": time_window,
        "geographic_focus": geographic_focus,
        "started_at": started.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "digest_text": summary,
        "perspectives": perspectives,
        "email_sent": email_sent,
        "recipient_chat_id": recipient_chat_id,
        "stages": result.get("stages", []),
    }
    out_file = RUNTIME_DIR / f"{_slugify(topic)}.json"
    out_file.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes topic-brief runner")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--time-window", default="24h")
    parser.add_argument("--focus", default="global")
    parser.add_argument("--recipients", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    recipients = None
    if args.recipients:
        recipients = [r.strip() for r in args.recipients.split(",") if r.strip()]

    result = run_topic_brief(
        topic=args.topic,
        time_window=args.time_window,
        geographic_focus=args.focus,
        recipients_email=recipients,
        dry_run=args.dry_run,
    )
    print(json.dumps({k: v for k, v in result.items() if k not in {"summary", "digest_text"}}, ensure_ascii=False, indent=2))
    if result.get("summary"):
        print("\n--- SUMMARY ---\n")
        print(result["summary"][:1500])
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
