#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка governance-артефактов: реестр агентов и требований."""

from __future__ import annotations

import json
from pathlib import Path

from digest_governance import (
    AGENT_REGISTRY_PATH,
    REQUIREMENTS_PATH,
    build_agent_registry,
    build_requirements_registry,
    write_registry_artifacts,
)


def main() -> int:
    write_registry_artifacts()
    out = {
        "status": "ok",
        "agent_registry": str(AGENT_REGISTRY_PATH),
        "requirements_registry": str(REQUIREMENTS_PATH),
        "agents": len(build_agent_registry().get("agents", [])),
        "requirements": len(build_requirements_registry().get("requirements", [])),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

