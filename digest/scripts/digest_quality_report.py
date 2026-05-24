#!/usr/bin/env python3
"""KPI report for digest_blocks artifact."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path(__file__).resolve().parent.parent / "runtime"
BLOCKS_FILE = RUNTIME_DIR / "digest_blocks_latest.json"
OUT_FILE = RUNTIME_DIR / "digest_quality_latest.json"


def _latin_ratio(text: str) -> float:
    words = re.findall(r"\b[\w\-]+\b", text or "")
    if not words:
        return 0.0
    latin = sum(1 for w in words if re.match(r"^[A-Za-z]", w))
    return latin / len(words)


def build_quality_report(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if payload is None:
        if not BLOCKS_FILE.is_file():
            return {"status": "error", "reason": "no_blocks"}
        payload = json.loads(BLOCKS_FILE.read_text(encoding="utf-8"))

    body_parts: list[str] = []
    dup_keys: list[str] = []
    seen: set[str] = set()
    from digest_content_quality import count_verification_prefixes, normalize_story_key  # noqa: WPS433

    for block in payload.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        text = str(block.get("digest_text") or "")
        body_parts.append(text)
        for para in re.split(r"\n\s*\n", text):
            key = normalize_story_key(para)
            if key:
                if key in seen:
                    dup_keys.append(key)
                seen.add(key)

    intro = ""
    intro_obj = payload.get("intro_overture")
    if isinstance(intro_obj, dict):
        intro = str(intro_obj.get("digest_text") or "")

    full = "\n\n".join([intro] + body_parts)
    foreign_paras = 0
    total_paras = 0
    for para in re.split(r"\n\s*\n", full):
        if len(para.strip()) < 40:
            continue
        total_paras += 1
        cyr = len(re.findall(r"[а-яёА-ЯЁ]", para))
        lat = len(re.findall(r"[a-zA-Z]", para))
        if lat > cyr:
            foreign_paras += 1

    rf_text = ""
    rf_obj = payload.get("rf_conclusion")
    if isinstance(rf_obj, dict):
        rf_text = str(rf_obj.get("digest_text") or "")

    verification_prefix_count = count_verification_prefixes(full) + count_verification_prefixes(rf_text)
    intro_chars = len(intro.strip())

    report = {
        "status": "ok",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "blocks_status": payload.get("status"),
        "quality_flag": payload.get("quality_flag"),
        "alerts": list(payload.get("alerts") or []),
        "kpi": {
            "latin_word_ratio": round(_latin_ratio(full), 4),
            "foreign_paragraph_ratio": round(foreign_paras / max(total_paras, 1), 4),
            "cross_block_duplicate_keys": dup_keys,
            "block_count": len(payload.get("blocks") or []),
            "verification_prefix_count": verification_prefix_count,
            "intro_char_count": intro_chars,
        },
        "critical": [],
    }
    if verification_prefix_count > 0:
        report["critical"].append("verification_prefix_in_body")
    if intro_chars < 80:
        report["critical"].append("intro_missing_or_short")
    if report["kpi"]["latin_word_ratio"] > 0.08:
        report["critical"].append("high_latin_word_ratio")
    if dup_keys:
        report["critical"].append("cross_block_duplicates")
    if payload.get("quality_flag") == "low":
        report["critical"].append("low_quality_flag")
    return report


def format_ops_telegram_alert(report: dict[str, Any]) -> str:
    """Compact ops notice for DIGEST_OPS_TELEGRAM_CHAT_ID."""
    lines = ["📊 Digest quality"]
    lines.append(f"status: {report.get('blocks_status') or report.get('status')}")
    qf = report.get("quality_flag")
    if qf:
        lines.append(f"quality_flag: {qf}")
    alerts = report.get("alerts") or []
    if alerts:
        lines.append("alerts: " + ", ".join(str(a) for a in alerts[:8]))
    critical = report.get("critical") or []
    if critical:
        lines.append("critical: " + ", ".join(str(c) for c in critical))
    kpi = report.get("kpi") or {}
    if kpi:
        lines.append(
            "kpi: blocks={block_count} latin={latin_word_ratio} dupes={dupes} "
            "verif_prefix={verif_prefix} intro_chars={intro_chars}".format(
                block_count=kpi.get("block_count"),
                latin_word_ratio=kpi.get("latin_word_ratio"),
                dupes=len(kpi.get("cross_block_duplicate_keys") or []),
                verif_prefix=kpi.get("verification_prefix_count"),
                intro_chars=kpi.get("intro_char_count"),
            )
        )
    if not critical and str(report.get("blocks_status") or "").lower() == "ok":
        return ""
    return "\n".join(lines)


def write_quality_report() -> Path:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    rep = build_quality_report()
    OUT_FILE.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return OUT_FILE


def main() -> int:
    path = write_quality_report()
    print(json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
