#!/usr/bin/env python3
"""Изолированная диагностика type=aggregator без flock пайплайна (параллельно с RUN7)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _ROOT / "digest" / "scripts"
_RUNTIME = _ROOT / "digest" / "runtime"
_CATALOG = _ROOT / "digest" / "sources_aggregator_only.yaml"
_LOG = _RUNTIME / "prerun_aggregator_smoke.log"
_SUMMARY = _RUNTIME / "prerun_aggregator_smoke_summary.json"

sys.path.insert(0, str(_SCRIPTS))


def _log(msg: str) -> None:
    line = f"## {msg}"
    print(line, flush=True)
    _LOG.parent.mkdir(parents=True, exist_ok=True)
    with _LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _load_catalog_entries() -> list[dict]:
    import yaml

    data = yaml.safe_load(_CATALOG.read_text(encoding="utf-8"))
    entries = data.get("sources") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict) and (e.get("type") or "").lower() == "aggregator"]


def _probe_catalog_urls(entries: list[dict]) -> list[dict]:
    from aggregators._common import extract_links, render_section

    rows: list[dict] = []
    for entry in entries:
        url = str(entry.get("url") or "").strip()
        fetch_profile = str(entry.get("fetch_profile") or "playwright_stealth")
        sid = str(entry.get("id") or "")
        if not url:
            rows.append({"id": sid, "status": "error", "error": "empty_url"})
            continue
        rendered = render_section(url, fetch_profile=fetch_profile, timeout_s=35)
        if rendered.get("error"):
            rows.append(
                {
                    "id": sid,
                    "url": url,
                    "status": "error",
                    "error": rendered.get("error"),
                    "fetch_profile": fetch_profile,
                }
            )
            continue
        html = rendered.get("html") or rendered.get("text") or ""
        links = extract_links(html, base_url=url, max_links=15)
        rows.append(
            {
                "id": sid,
                "url": url,
                "status": "ok",
                "fetch_profile": fetch_profile,
                "html_bytes": len(html.encode("utf-8", errors="ignore")),
                "links_count": len(links),
                "sample_titles": [ln.get("title", "")[:80] for ln in links[:3]],
            }
        )
    return rows


def _run_aggregator_module(module: str, out_path: Path) -> dict:
    cmd = [sys.executable, "-m", f"digest.scripts.aggregators.{module}", "--out", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=str(_ROOT))
    preview = {}
    if proc.stdout.strip():
        try:
            preview = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            preview = {"raw": proc.stdout.strip()[:500]}
    body = {}
    if out_path.is_file():
        try:
            body = json.loads(out_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            body = {}
    sections = len(body.get("items") or [])
    errors = len(body.get("errors") or [])
    links_total = sum(int(s.get("links_count") or 0) for s in (body.get("items") or []))
    return {
        "module": module,
        "returncode": proc.returncode,
        "stdout_preview": preview,
        "stderr_tail": (proc.stderr or "")[-800:],
        "sections_ok": sections,
        "errors": errors,
        "links_total": links_total,
        "out": str(out_path),
    }


def main() -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    _log(f"PRERUN_AGG_SMOKE {stamp} parallel_with_run7=1")

    if not _CATALOG.is_file():
        _log(f"AGG_SMOKE_FAIL missing_catalog={_CATALOG}")
        return 2

    entries = _load_catalog_entries()
    _log(f"AGG_CATALOG_ENTRIES count={len(entries)} path={_CATALOG}")

    catalog_probe = _probe_catalog_urls(entries)
    ok_probe = sum(1 for r in catalog_probe if r.get("status") == "ok" and int(r.get("links_count") or 0) > 0)
    _log(f"AGG_CATALOG_PROBE ok_with_links={ok_probe}/{len(catalog_probe)}")

    skip_profiles = os.environ.get("HERMES_AGG_SMOKE_SKIP_PROFILES", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    profile_runs: list[dict] = []
    if skip_profiles:
        _log("AGG_PROFILE_SKIPPED HERMES_AGG_SMOKE_SKIP_PROFILES=1 (parallel with X RUN7)")
    else:
        for mod, out_name in (
            ("newsnow", "prerun_agg_profile_newsnow.json"),
            ("dahab_pro", "prerun_agg_profile_dahab_pro.json"),
        ):
            out_path = _RUNTIME / out_name
            _log(f"AGG_PROFILE_START module={mod}")
            profile_runs.append(_run_aggregator_module(mod, out_path))
            last = profile_runs[-1]
            _log(
                f"AGG_PROFILE_DONE module={mod} rc={last.get('returncode')} "
                f"sections={last.get('sections_ok')} errors={last.get('errors')} "
                f"links={last.get('links_total')}"
            )

    summary = {
        "timestamp_utc": stamp,
        "catalog_path": str(_CATALOG),
        "catalog_probe": catalog_probe,
        "catalog_probe_ok_with_links": ok_probe,
        "profile_runs": profile_runs,
        "acceptance_hint": "catalog: links_count>=1 per id; profiles: sections_ok>=1 and errors minimal",
    }
    _SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"AGG_SMOKE_SUMMARY path={_SUMMARY}")

    if ok_probe < 1:
        _log("AGG_SMOKE_WARN catalog_probe produced no links (check web_render / VPN)")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
