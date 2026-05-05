#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Одиночный leaf-вызов delegate_task в изолированном HERMES_HOME (profiles/<name>).

Запуск: python3 delegate_profile_worker.py <profile> <params_json_path>
params_json: {"goal": "...", "context": "...", "toolsets": ["file","web"]}
stdout: сырой JSON-ответ delegate_task (как в родительском процессе).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 3:
        print(json.dumps({"error": "usage: delegate_profile_worker.py <profile> <params_json_path>"}), file=sys.stderr)
        return 2
    profile = sys.argv[1].strip()
    params_path = Path(sys.argv[2])
    hermes_root = Path("/home/maksim/.hermes").resolve()
    home = hermes_root / "profiles" / profile
    if not home.is_dir():
        print(json.dumps({"error": f"profile_home_missing:{home}"}), file=sys.stderr)
        return 2
    os.environ["HERMES_HOME"] = str(home)
    agent_root = str(hermes_root / "hermes-agent")
    scripts_root = str(hermes_root / "digest" / "scripts")
    if agent_root not in sys.path:
        sys.path.insert(0, agent_root)
    if scripts_root not in sys.path:
        sys.path.insert(0, scripts_root)
    params = json.loads(params_path.read_text(encoding="utf-8"))
    goal = str(params.get("goal") or "")
    context = str(params.get("context") or "")
    toolsets = params.get("toolsets") or ["file", "web"]
    from digest_hermes_delegation import get_parent_agent, reset_parent_agent
    from tools.delegate_tool import delegate_task

    reset_parent_agent()
    parent = get_parent_agent()
    raw = delegate_task(
        goal=goal,
        context=context,
        toolsets=toolsets,
        role="leaf",
        parent_agent=parent,
    )
    sys.stdout.write(raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
