#!/usr/bin/env python3
"""Env-профили quality rollout v12: baseline vs phased rollout (откат без смены кода)."""

from __future__ import annotations

import os
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/maksim/.hermes"))
CONFIG_DIR = HERMES_HOME / "digest" / "config"
BASELINE_ENV = CONFIG_DIR / "quality_rollout_baseline.env"
PHASE_ENVS = {
    1: CONFIG_DIR / "quality_rollout_v12_phase1.env",
    2: CONFIG_DIR / "quality_rollout_v12_phase2.env",
    3: CONFIG_DIR / "quality_rollout_v12_phase3.env",
}


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _load_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        out[key.strip()] = val.strip()
    return out


def apply_env_file(path: Path, *, override: bool = True) -> list[str]:
    """Apply key=value pairs to os.environ. Returns applied keys."""
    applied: list[str] = []
    for key, val in _load_env_file(path).items():
        if override:
            os.environ[key] = val
        else:
            os.environ.setdefault(key, val)
        applied.append(key)
    return applied


def apply_baseline(*, override: bool = True) -> list[str]:
    """Restore known-good v11 rollout env."""
    os.environ["DIGEST_QUALITY_ROLLOUT_ACTIVE"] = "0"
    os.environ["DIGEST_QUALITY_ROLLOUT_PHASE"] = "0"
    return apply_env_file(BASELINE_ENV, override=override)


def apply_rollout_phase(phase: int, *, override: bool = True) -> list[str]:
    if phase not in PHASE_ENVS:
        raise ValueError(f"Unknown rollout phase: {phase}")
    os.environ["DIGEST_QUALITY_ROLLOUT_ACTIVE"] = "1"
    os.environ["DIGEST_QUALITY_ROLLOUT_PHASE"] = str(phase)
    keys = apply_env_file(BASELINE_ENV, override=override)
    for p in range(1, phase + 1):
        path = PHASE_ENVS[p]
        keys.extend(apply_env_file(path, override=override))
    return keys


def apply_collect_rollout_defaults() -> None:
    """
    Called from digest_collect_env after standard defaults.
    If DIGEST_QUALITY_ROLLOUT_ACTIVE=1, apply phase file (non-override for keys already set in parent env).
    Otherwise ensure baseline rollout flags are setdefault only.
    """
    if _truthy("DIGEST_QUALITY_ROLLOUT_ACTIVE"):
        try:
            phase = int(os.environ.get("DIGEST_QUALITY_ROLLOUT_PHASE", "1"))
        except ValueError:
            phase = 1
        apply_rollout_phase(phase, override=False)
    else:
        for key, val in _load_env_file(BASELINE_ENV).items():
            os.environ.setdefault(key, val)


def snapshot_current_env(path: Path | None = None) -> Path:
    """Write current quality-related env for manual backup before rollout."""
    out = path or (HERMES_HOME / "digest" / "runtime" / "quality_env_snapshot_latest.env")
    keys = sorted(
        k
        for k in os.environ
        if k.startswith(
            (
                "DIGEST_QUALITY_",
                "DIGEST_RULES_",
                "DIGEST_STYLE_",
                "DIGEST_PUBLISH_",
                "DIGEST_TOPIC_",
                "DIGEST_FORBID_",
                "DIGEST_EDITORIAL_",
                "DIGEST_BLOCKS_",
            )
        )
    )
    lines = [f"# snapshot {out.name}", *(f"{k}={os.environ[k]}" for k in keys)]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-baseline", action="store_true")
    parser.add_argument("--apply-phase", type=int, default=0)
    parser.add_argument("--snapshot", type=Path, nargs="?", const=None, default=None)
    args = parser.parse_args()
    if args.snapshot:
        p = snapshot_current_env(args.snapshot)
        print(str(p))
        return 0
    if args.apply_baseline:
        keys = apply_baseline(override=True)
        print(f"applied {len(keys)} keys from baseline")
        return 0
    if args.apply_phase > 0:
        keys = apply_rollout_phase(args.apply_phase, override=True)
        print(f"applied phase {args.apply_phase}: {len(keys)} keys")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
