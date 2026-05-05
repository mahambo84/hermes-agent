"""
digest/engine/pipeline.py — общий движок конвейера для military-digest и
topic-brief (K1).

* Класс `DigestPipeline(profile)` оркестрирует все стадии: collect → cluster
  → assess → assemble → editorial → deliver.
* Профиль читается из YAML в `digest/profiles/<name>.yaml`.
* Каждая стадия — отдельная функция-метод; легко переопределить или
  пропустить (например, для topic-brief нет cron-доставки).

Сценарии использования:
* Cron military-digest: `DigestPipeline.from_yaml("digest/profiles/military_digest.yaml").run()`.
* /topic_brief: `DigestPipeline.from_yaml("...topic_brief.yaml", overrides={...}).run()`.
* CLI: `python -m digest.engine.pipeline --profile <path> --topic <text>`.
"""
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger("hermes.digest.engine")
DIGEST_ROOT = Path("/home/maksim/.hermes/digest")
SCRIPTS = DIGEST_ROOT / "scripts"


@dataclass
class DigestProfile:
    """Параметры пайплайна. Загружается из YAML или собирается в памяти."""

    name: str
    time_window: str = "24h"
    topic_filter: str | dict | None = None
    geographic_focus: str = "global"
    source_classes: list[str] = field(default_factory=lambda: ["C1", "C2", "C3", "C4"])
    recipients: list[str] = field(default_factory=list)
    template_path: str | None = None
    min_perspectives: int = 0
    delivery_channels: list[str] = field(default_factory=lambda: ["telegram", "email"])
    extras: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DigestProfile":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(
            name=data.get("name") or Path(path).stem,
            time_window=data.get("time_window", "24h"),
            topic_filter=data.get("topic_filter"),
            geographic_focus=data.get("geographic_focus", "global"),
            source_classes=list(data.get("source_classes", ["C1", "C2", "C3", "C4"])),
            recipients=list(data.get("recipients", []) or []),
            template_path=data.get("template_path"),
            min_perspectives=int(data.get("min_perspectives", 0)),
            delivery_channels=list(data.get("delivery_channels", ["telegram", "email"])),
            extras=data.get("extras", {}) or {},
        )


class DigestPipeline:
    """Минимальный orchestrator. Делегирует стадии в существующие скрипты."""

    def __init__(self, profile: DigestProfile, run_id: str | None = None) -> None:
        self.profile = profile
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.runtime_root = DIGEST_ROOT / "runtime"
        self.run_dir = self.runtime_root / "pipelines" / profile.name / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.results: dict[str, Any] = {
            "run_id": self.run_id,
            "profile": profile.name,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "stages": [],
        }

    # ---- helpers ----

    @classmethod
    def from_yaml(cls, path: str | Path, overrides: dict | None = None) -> "DigestPipeline":
        profile = DigestProfile.from_yaml(path)
        if overrides:
            for k, v in overrides.items():
                if hasattr(profile, k):
                    setattr(profile, k, v)
                else:
                    profile.extras[k] = v
        return cls(profile)

    def _invoke(self, script: Path, args: list[str], timeout_s: int = 600) -> dict:
        cmd = [sys.executable, str(script), *args]
        started = time.monotonic()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            return {
                "ok": proc.returncode == 0,
                "rc": proc.returncode,
                "stdout": (proc.stdout or "")[-2000:],
                "stderr": (proc.stderr or "")[-1500:],
                "elapsed_s": int(time.monotonic() - started),
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "elapsed_s": int(time.monotonic() - started)}

    def _add_stage(self, name: str, result: dict) -> None:
        self.results["stages"].append({"stage": name, **result})
        logger.info("stage %s ok=%s elapsed_s=%s", name, result.get("ok"), result.get("elapsed_s"))

    # ---- stages ----

    def collect(self) -> dict:
        result = self._invoke(
            SCRIPTS / "collect_sources.py",
            ["--time-window", self.profile.time_window],
            timeout_s=900,
        )
        self._add_stage("collect", result)
        return result

    def cluster(self) -> dict:
        result = self._invoke(SCRIPTS / "vector_clustering.py", [], timeout_s=300)
        self._add_stage("cluster", result)
        return result

    def assess(self) -> dict:
        result = self._invoke(
            SCRIPTS / "assess_news_batched.py",
            ["--batch-size", str(self.profile.extras.get("assess_batch_size", 10))],
            timeout_s=900,
        )
        self._add_stage("assess", result)
        return result

    def assemble(self) -> dict:
        args: list[str] = []
        if self.profile.template_path:
            args = ["--template", self.profile.template_path]
        result = self._invoke(SCRIPTS / "assemble_digest.py", args, timeout_s=600)
        self._add_stage("assemble", result)
        return result

    def editorial(self) -> dict:
        result = self._invoke(SCRIPTS / "editorial_gate.py", [], timeout_s=120)
        self._add_stage("editorial", result)
        return result

    def deliver(self) -> dict:
        # ! K1: deliver — placeholder. Реальная доставка управляется gateway/email.
        # ! Пайплайн только записывает recipients в delivery.json для последующего pick-up.
        delivery = {
            "channels": self.profile.delivery_channels,
            "recipients": self.profile.recipients,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        out = self.run_dir / "delivery.json"
        out.write_text(json.dumps(delivery, ensure_ascii=False, indent=2), encoding="utf-8")
        result = {"ok": True, "delivery_meta": str(out)}
        self._add_stage("deliver", result)
        return result

    # ---- orchestration ----

    def run(self, *, skip_stages: list[str] | None = None) -> dict:
        skip = set(skip_stages or [])
        for stage_name in ("collect", "cluster", "assess", "assemble", "editorial", "deliver"):
            if stage_name in skip:
                continue
            method = getattr(self, stage_name)
            try:
                method()
            except Exception as exc:  # noqa: BLE001
                self._add_stage(stage_name, {"ok": False, "error": str(exc)})
                break
        self.results["completed_at"] = datetime.now(timezone.utc).isoformat()
        self.results["ok"] = all(s.get("ok") for s in self.results["stages"])
        manifest = self.run_dir / "manifest.json"
        manifest.write_text(json.dumps(self.results, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.results


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes digest engine")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--topic", default=None, help="Topic for topic-brief")
    parser.add_argument("--time-window", default=None)
    parser.add_argument("--focus", default=None)
    parser.add_argument("--recipients", default=None)
    parser.add_argument("--skip", nargs="*", default=[])
    args = parser.parse_args()

    overrides: dict[str, Any] = {}
    if args.topic:
        overrides["topic_filter"] = {"keywords": [args.topic], "semantic": True}
    if args.time_window:
        overrides["time_window"] = args.time_window
    if args.focus:
        overrides["geographic_focus"] = args.focus
    if args.recipients:
        overrides["recipients"] = [r.strip() for r in args.recipients.split(",") if r.strip()]

    pipeline = DigestPipeline.from_yaml(args.profile, overrides=overrides or None)
    result = pipeline.run(skip_stages=args.skip)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
