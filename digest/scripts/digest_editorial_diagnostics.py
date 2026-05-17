#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnostics for editorial_chain artifacts and last subprocess run."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DIGEST_ROOT = SCRIPTS_DIR.parent
HERMES_HOME = DIGEST_ROOT.parent
RUNTIME_DIR = DIGEST_ROOT / "runtime"
DRAFT_FILE = RUNTIME_DIR / "digest_draft_latest.json"
EDITORIAL_FILE = RUNTIME_DIR / "editorial_chain_latest.json"
DEBUG_FILE = RUNTIME_DIR / "editorial_chain_debug_latest.json"
LAST_RUN_FILE = RUNTIME_DIR / "editorial_chain_last_run.json"
CONFIG_FILE = HERMES_HOME / "config.yaml"

MIN_FINAL_CHARS = 500
FRESHNESS_MAX_HOURS = 48


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _file_mtime(path: Path) -> datetime | None:
    if not path.is_file():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def _load_yaml_model_base_url() -> str | None:
    if not CONFIG_FILE.is_file():
        return None
    try:
        import yaml

        cfg = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
        model = cfg.get("model") or {}
        if isinstance(model, dict):
            return str(model.get("base_url") or "").strip() or None
    except Exception as exc:  # noqa: BLE001
        return f"config_error:{exc}"
    return None


def _lm_reachable(base_url: str | None) -> tuple[bool, str]:
    if not base_url or not isinstance(base_url, str) or base_url.startswith("config_error"):
        return False, "no_base_url"
    url = base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status == 200, f"http_{resp.status}"
    except urllib.error.URLError as exc:
        return False, str(exc)[:200]
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


def build_report() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    draft_exists = DRAFT_FILE.is_file()
    draft: dict[str, Any] = {}
    if draft_exists:
        try:
            draft = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            checks.append(_check("draft_parseable", False, str(exc)))
            draft = {}
    has_draft_body = bool(
        str(draft.get("main_thesis") or "").strip()
        or str(draft.get("body_bullets") or "").strip()
    )
    checks.append(_check("draft_exists", draft_exists, str(DRAFT_FILE)))
    checks.append(_check("draft_has_content", has_draft_body, "main_thesis or body_bullets"))

    editorial_exists = EDITORIAL_FILE.is_file()
    editorial: dict[str, Any] = {}
    if editorial_exists:
        try:
            editorial = json.loads(EDITORIAL_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            checks.append(_check("editorial_parseable", False, str(exc)))
            editorial = {}
    final_text = str(editorial.get("final_text") or "")
    status = str(editorial.get("status") or "")
    stages = editorial.get("stages") or []
    checks.append(_check("editorial_artifact_exists", editorial_exists, str(EDITORIAL_FILE)))
    checks.append(
        _check(
            "final_text_nonempty",
            len(final_text) >= MIN_FINAL_CHARS,
            f"chars={len(final_text)} min={MIN_FINAL_CHARS}",
        )
    )
    honest = not (status == "ok" and len(final_text) < MIN_FINAL_CHARS)
    checks.append(_check("status_honest", honest, f"status={status!r} chars={len(final_text)}"))

    author_chars = 0
    term_chars = 0
    if isinstance(stages, list):
        for row in stages:
            if not isinstance(row, dict):
                continue
            stage = row.get("stage")
            try:
                chars = int(row.get("chars") or 0)
            except (TypeError, ValueError):
                chars = 0
            if stage == "author":
                author_chars = chars
            elif stage == "terminology":
                term_chars = chars
    progression_ok = author_chars > 0 and (term_chars >= max(500, author_chars // 2))
    checks.append(
        _check(
            "stages_progression",
            progression_ok,
            f"author={author_chars} terminology={term_chars}",
        )
    )

    draft_mtime = _file_mtime(DRAFT_FILE)
    editorial_mtime = _file_mtime(EDITORIAL_FILE)
    if draft_mtime and editorial_mtime:
        delta_h = (editorial_mtime - draft_mtime).total_seconds() / 3600.0
        fresh_ok = -1.0 <= delta_h <= FRESHNESS_MAX_HOURS
        checks.append(
            _check(
                "draft_vs_editorial_freshness",
                fresh_ok,
                f"editorial_minus_draft_hours={delta_h:.2f}",
            )
        )
    else:
        checks.append(_check("draft_vs_editorial_freshness", False, "missing_mtime"))

    if LAST_RUN_FILE.is_file():
        try:
            last_run = json.loads(LAST_RUN_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            last_run = {}
        lr_ok = (
            not last_run.get("timed_out")
            and int(last_run.get("returncode", -1)) == 0
        )
        checks.append(
            _check(
                "last_run_log",
                lr_ok,
                f"rc={last_run.get('returncode')} timed_out={last_run.get('timed_out')}",
            )
        )
    else:
        checks.append(_check("last_run_log", False, "no editorial_chain_last_run.json"))

    debug_exists = DEBUG_FILE.is_file()
    checks.append(_check("debug_artifact_exists", debug_exists, str(DEBUG_FILE)))

    base_url = _load_yaml_model_base_url()
    lm_ok, lm_detail = _lm_reachable(base_url if isinstance(base_url, str) else None)
    checks.append(_check("lm_reachable", lm_ok, lm_detail))

    ok = all(c["ok"] for c in checks)
    return {
        "ok": ok,
        "checked_at_utc": _utc_now().isoformat(),
        "checks": checks,
        "artifacts": {
            "draft": str(DRAFT_FILE),
            "editorial": str(EDITORIAL_FILE),
            "debug": str(DEBUG_FILE),
            "last_run": str(LAST_RUN_FILE),
        },
    }


def main() -> int:
    report = build_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = [c for c in report["checks"] if not c["ok"]]
    if failed:
        print("\n--- summary (failed) ---", file=sys.stderr)
        for row in failed:
            print(f"  FAIL {row['name']}: {row['detail']}", file=sys.stderr)
    else:
        print("\n--- summary: all checks passed ---", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
