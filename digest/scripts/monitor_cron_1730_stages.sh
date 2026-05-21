#!/usr/bin/env bash
# * Poll digest/cron log and emit stage lines for battle run monitoring.
set -euo pipefail
LOG="${1:-/home/maksim/.hermes/digest/runtime/cron_1730_battle.log}"
OUT="${2:-/home/maksim/.hermes/digest/runtime/cron_1730_stage_status.txt}"
while true; do
  {
    echo "=== $(date -u +%Y-%m-%dT%H:%MZ) ==="
    pgrep -af "digest_collect_sources_1730|collect_sources.py|digest_pipeline_orchestrator|hermes cron tick|run_agent" 2>/dev/null | head -6 || echo "processes: none"
    grep -E '^## |DIGEST_PIPELINE_COMPLETE|collect_sources exited|fatal_error|PIPELINE_LOCKED' "$LOG" 2>/dev/null | tail -12 || true
    if [[ -f /home/maksim/.hermes/digest/runtime/evidence_table_latest.json ]]; then
      python3 -c "import json;d=json.load(open('/home/maksim/.hermes/digest/runtime/evidence_table_latest.json'));print('evidence events_total=',d.get('events_total'))" 2>/dev/null || true
    fi
    if [[ -f /home/maksim/.hermes/digest/runtime/pipeline_diagnostics_latest.json ]]; then
      python3 -c "import json;d=json.load(open('/home/maksim/.hermes/digest/runtime/pipeline_diagnostics_latest.json'));print('orch',d.get('events_done'),'/',d.get('events_total'),d.get('status_label'),(d.get('alerts') or [])[:2])" 2>/dev/null || true
    fi
  } >>"$OUT"
  sleep 90
done
