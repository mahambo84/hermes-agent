"""
topic_brief_run.py — оркестратор тематической сводки (K4).

* depth=full: полный collect по каталогу → topic filter → orchestrator → perspectives → reaction.
* depth=light|normal: урезанный DigestPipeline (обратная совместимость).

Public API: `run_topic_brief(...)`.

CLI:
    python topic_brief_run.py --topic "..." --depth full [--time-window 72h]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("hermes.topic_brief")

DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
SCRIPTS_DIR = DIGEST_ROOT / "scripts"
ENGINE_PROFILE = DIGEST_ROOT / "profiles/topic_brief.yaml"
FULL_PROFILE = DIGEST_ROOT / "profiles/topic_brief_full.yaml"
RUNTIME_DIR = DIGEST_ROOT / "runtime/topic_brief"
EVIDENCE_FILE = DIGEST_ROOT / "runtime/evidence_table_latest.json"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Zа-яА-Я0-9]+", "-", text.strip().lower())
    return slug[:60].strip("-") or "topic"


def _time_window_hours(time_window: str) -> int:
    tw = (time_window or "72h").strip().lower()
    if tw.endswith("h"):
        try:
            return max(1, int(tw[:-1]))
        except ValueError:
            return 72
    if tw.endswith("d"):
        try:
            return max(1, int(tw[:-1])) * 24
        except ValueError:
            return 72
    return 72


def _invoke(cmd: list[str], *, timeout_s: int, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            env=env,
        )
        return {
            "ok": proc.returncode == 0,
            "rc": proc.returncode,
            "stdout": (proc.stdout or "")[-3000:],
            "stderr": (proc.stderr or "")[-2000:],
            "elapsed_s": int((datetime.now(timezone.utc) - started).total_seconds()),
            "cmd": " ".join(cmd[:4]) + ("..." if len(cmd) > 4 else ""),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "elapsed_s": timeout_s, "cmd": cmd[0]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "cmd": cmd[0]}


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


def evidence_events_to_clusters(events: list[dict]) -> list[dict]:
    """Преобразует события evidence в кластеры для perspective_subagent."""
    clusters: list[dict] = []
    for ev in events:
        src_class = "C2"
        feed = str(ev.get("source_feed") or "")
        if "t.me" in feed:
            src_class = "C3"
        clusters.append(
            {
                "title": ev.get("title") or "",
                "summary": ev.get("body") or ev.get("summary") or ev.get("title") or "",
                "sources": [
                    {
                        "name": feed or ev.get("source_url") or "source",
                        "class": src_class,
                        "url": ev.get("source_url") or "",
                        "language": "ru" if re.search(r"[а-яА-Я]", str(ev.get("title") or "")) else "en",
                    }
                ],
            }
        )
    return clusters


def _push_to_honcho(topic: str, summary: str) -> bool:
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
    if not recipients:
        return False
    try:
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


def _build_env_base() -> dict[str, str]:
    return {k: v for k, v in os.environ.items()}


def run_topic_brief_full(
    *,
    topic: str,
    time_window: str,
    geographic_focus: str,
    run_dir: Path,
    dry_run: bool,
) -> dict[str, Any]:
    from digest_collect_env import apply_collect_env, apply_llm_selection_defaults

    stages: list[dict[str, Any]] = []
    slug = _slugify(topic)
    run_id = run_dir.name
    py = sys.executable
    env = _build_env_base()

    if dry_run:
        manifest = {
            "ok": True,
            "dry_run": True,
            "run_id": run_id,
            "run_dir": str(run_dir),
            "topic": topic,
            "time_window": time_window,
            "stages": [{"stage": "dry_run", "ok": True}],
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest

    sources_path = apply_collect_env("topic_brief_full", mode="topic_brief")
    apply_llm_selection_defaults()
    hours = _time_window_hours(time_window)
    os.environ["HERMES_DIGEST_WINDOW_HOURS"] = str(hours)
    os.environ["HERMES_DIGEST_TOPIC_QUERY"] = topic
    os.environ["HERMES_DIGEST_TOPIC_KEYWORDS"] = ",".join(
        w for w in re.split(r"\W+", topic) if len(w) > 2
    )[:500]
    env = _build_env_base()

    collect_timeout = int(env.get("DIGEST_COLLECT_TIMEOUT_SEC", "5400"))
    collect = _invoke([py, str(SCRIPTS_DIR / "collect_sources.py")], timeout_s=collect_timeout, env=env)
    collect["stage"] = "collect"
    stages.append(collect)

    filtered_path = run_dir / "filtered_evidence.json"
    evidence_backup = run_dir / "evidence_table_backup.json"
    if EVIDENCE_FILE.exists():
        shutil.copy2(EVIDENCE_FILE, evidence_backup)

    filt = _invoke(
        [
            py,
            str(SCRIPTS_DIR / "topic_event_filter.py"),
            "--topic",
            topic,
            "--input",
            str(EVIDENCE_FILE),
            "--output",
            str(filtered_path),
        ],
        timeout_s=600,
        env=env,
    )
    filt["stage"] = "topic_filter"
    stages.append(filt)

    event_ids: list[str] = []
    if filtered_path.exists():
        filtered = json.loads(filtered_path.read_text(encoding="utf-8"))
        event_ids = list(filtered.get("event_ids") or [])
        filtered_path.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
        shutil.copy2(filtered_path, EVIDENCE_FILE)

    backend = env.get("DIGEST_PIPELINE_BACKEND", "hermes_delegate")
    orch_argv = [
        py,
        str(SCRIPTS_DIR / "digest_pipeline_orchestrator.py"),
        "--mode",
        "daily",
        "--backend",
        backend,
    ]
    if event_ids:
        orch_argv.extend(["--limit-events", str(len(event_ids))])
    orch = _invoke(orch_argv, timeout_s=int(env.get("DIGEST_MULTI_AGENT_TIMEOUT_SEC", "3600") or 3600), env=env)
    orch["stage"] = "orchestrator"
    stages.append(orch)

    clusters: list[dict] = []
    if filtered_path.exists():
        filtered = json.loads(filtered_path.read_text(encoding="utf-8"))
        clusters = evidence_events_to_clusters(filtered.get("events") or [])
    if not clusters:
        clusters = _load_clusters()

    clusters_path = run_dir / "clusters.json"
    clusters_path.write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")

    perspectives_path = run_dir / "perspectives.json"
    persp = _invoke(
        [
            py,
            str(SCRIPTS_DIR / "perspective_subagent.py"),
            "--clusters",
            str(clusters_path),
            "--profile",
            str(FULL_PROFILE),
            "--out",
            str(perspectives_path),
        ],
        timeout_s=180,
        env=env,
    )
    persp["stage"] = "perspectives"
    stages.append(persp)

    reaction_md = run_dir / "reaction.md"
    meta_path = run_dir / "reaction_meta.json"
    asm = _invoke(
        [
            py,
            str(SCRIPTS_DIR / "assemble_topic_reaction.py"),
            "--topic",
            topic,
            "--time-window",
            time_window,
            "--focus",
            geographic_focus,
            "--perspectives",
            str(perspectives_path),
            "--output",
            str(reaction_md),
            "--meta-out",
            str(meta_path),
        ],
        timeout_s=300,
        env=env,
    )
    asm["stage"] = "assemble_reaction"
    stages.append(asm)

    gate = _invoke([py, str(SCRIPTS_DIR / "editorial_gate.py")], timeout_s=120, env=env)
    gate["stage"] = "editorial_gate"
    stages.append(gate)

    manifest = {
        "run_id": run_id,
        "topic": topic,
        "slug": slug,
        "time_window": time_window,
        "geographic_focus": geographic_focus,
        "sources_file": str(sources_path),
        "window_hours": hours,
        "event_ids": event_ids,
        "stages": stages,
        "artifacts": {
            "filtered_evidence": str(filtered_path),
            "perspectives": str(perspectives_path),
            "reaction_md": str(reaction_md),
            "reaction_meta": str(meta_path),
        },
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "ok": all(s.get("ok") for s in stages if s.get("stage") not in ("editorial_gate",)),
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if evidence_backup.exists():
        shutil.copy2(evidence_backup, EVIDENCE_FILE)

    return manifest


def run_topic_brief_engine(
    *,
    topic: str,
    time_window: str,
    geographic_focus: str,
    dry_run: bool,
) -> dict[str, Any]:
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
    pipeline = DigestPipeline.from_yaml(str(ENGINE_PROFILE), overrides=overrides)
    if dry_run:
        return {"ok": True, "stages": [], "dry_run": True}
    return pipeline.run(skip_stages=["deliver"])


def run_topic_brief(
    *,
    topic: str,
    time_window: str = "72h",
    geographic_focus: str = "global",
    depth: str = "full",
    recipient_chat_id: str | None = None,
    recipients_email: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Executes topic-brief end-to-end and returns dict with summary/meta."""
    started = datetime.now(timezone.utc)
    slug = _slugify(topic)
    run_id = uuid.uuid4().hex[:12]
    run_dir = RUNTIME_DIR / slug / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    if depth == "full":
        pipeline_result = run_topic_brief_full(
            topic=topic,
            time_window=time_window,
            geographic_focus=geographic_focus,
            run_dir=run_dir,
            dry_run=dry_run,
        )
    else:
        pipeline_result = run_topic_brief_engine(
            topic=topic,
            time_window=time_window,
            geographic_focus=geographic_focus,
            dry_run=dry_run,
        )

    perspectives_path = run_dir / "perspectives.json"
    perspectives: dict[str, Any] = {}
    if perspectives_path.exists():
        try:
            perspectives = json.loads(perspectives_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            perspectives = {}

    summary = ""
    reaction_md = run_dir / "reaction.md"
    if reaction_md.exists():
        summary = reaction_md.read_text(encoding="utf-8")
    if not summary:
        digest_path = DIGEST_ROOT / "runtime/digest_latest.md"
        if digest_path.exists():
            summary = digest_path.read_text(encoding="utf-8")
    if not summary and perspectives:
        lines = [
            f"Международная реакция на событие: {topic}",
            "",
            f"Окно: {time_window}, фокус: {geographic_focus}",
            "",
        ]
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

    ok = pipeline_result.get("ok", False)
    if dry_run:
        ok = True

    out = {
        "ok": ok,
        "topic": topic,
        "depth": depth,
        "time_window": time_window,
        "geographic_focus": geographic_focus,
        "run_id": run_id,
        "run_dir": str(run_dir),
        "started_at": started.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "digest_text": summary,
        "perspectives": perspectives,
        "email_sent": email_sent,
        "recipient_chat_id": recipient_chat_id,
        "stages": pipeline_result.get("stages", []),
        "manifest_path": str(run_dir / "manifest.json"),
    }
    out_file = RUNTIME_DIR / f"{slug}_latest.json"
    out_file.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> int:
    from topic_brief_command_parser import parse_topic_brief_command

    parser = argparse.ArgumentParser(description="Hermes topic-brief runner")
    parser.add_argument("--topic", default=None)
    parser.add_argument("--command", default=None, help="Полная строка /topic_brief ...")
    parser.add_argument("--time-window", default=None)
    parser.add_argument("--focus", default=None)
    parser.add_argument("--depth", default=None, choices=["light", "normal", "full"])
    parser.add_argument("--recipients", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.command:
        parsed = parse_topic_brief_command(args.command)
        topic = parsed.topic
        time_window = args.time_window or parsed.time_window
        geographic_focus = args.focus or parsed.geographic_focus
        depth = args.depth or parsed.depth
    else:
        if not args.topic:
            parser.error("--topic or --command required")
        topic = args.topic
        time_window = args.time_window or "72h"
        geographic_focus = args.focus or "global"
        depth = args.depth or "full"

    recipients = None
    if args.recipients:
        recipients = [r.strip() for r in args.recipients.split(",") if r.strip()]

    result = run_topic_brief(
        topic=topic,
        time_window=time_window,
        geographic_focus=geographic_focus,
        depth=depth,
        recipients_email=recipients,
        dry_run=args.dry_run,
    )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in {"summary", "digest_text", "perspectives"}},
            ensure_ascii=False,
            indent=2,
        )
    )
    if result.get("summary"):
        print("\n--- SUMMARY ---\n")
        print(result["summary"][:2000])
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
