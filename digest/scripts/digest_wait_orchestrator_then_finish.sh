#!/usr/bin/env bash
# * Waits for orchestrator PID, then assemble + editorial + diagnostics.
# * Optional: --control-12h after pause; --pid PID; --run-id RUN_ID
set -euo pipefail

HERMES_HOME="${HERMES_HOME:-/home/maksim/.hermes}"
SCRIPTS="${HERMES_HOME}/digest/scripts"
RUNTIME="${HERMES_HOME}/digest/runtime"
PID="${DIGEST_ORCH_PID:-1050005}"
RUN_ID="${DIGEST_RUN_ID:-20260517T163258Z_2cf6c29f}"
MANIFEST="${RUNTIME}/pipeline/${RUN_ID}/manifest.json"
LOG="${RUNTIME}/digest_wait_orchestrator_${RUN_ID}.log"
POLL_SEC="${POLL_SEC:-120}"
STALL_MIN="${STALL_MIN:-45}"
CONTROL_12H=0
PAUSE_BEFORE_12H_SEC="${PAUSE_BEFORE_12H_SEC:-1800}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pid) PID="$2"; shift 2 ;;
    --run-id) RUN_ID="$2"; MANIFEST="${RUNTIME}/pipeline/${RUN_ID}/manifest.json"; shift 2 ;;
    --control-12h) CONTROL_12H=1; shift ;;
    --pause-sec) PAUSE_BEFORE_12H_SEC="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: $0 [--pid PID] [--run-id ID] [--control-12h] [--pause-sec N]"
      exit 0
      ;;
    *)
      if [[ "$1" =~ ^[0-9]+$ ]]; then
        PID="$1"
        shift
      else
        echo "Unknown arg: $1" >&2
        exit 2
      fi
      ;;
  esac
done

exec > >(tee -a "$LOG") 2>&1
echo "## DIGEST_WAIT_START $(date -u +%Y-%m-%dT%H:%M:%SZ) pid=${PID} run_id=${RUN_ID}"

last_mtime=0
stall_checks=0

while kill -0 "$PID" 2>/dev/null; do
  if [[ -f "$MANIFEST" ]]; then
    mtime=$(stat -c %Y "$MANIFEST" 2>/dev/null || echo 0)
    counts=$(python3 -c "
import json
from pathlib import Path
from collections import Counter
m=json.loads(Path('${MANIFEST}').read_text())
print(dict(Counter(m['item_status'].values())))
" 2>/dev/null || echo "{}")
    echo "## DIGEST_WAIT_POLL $(date -u +%Y-%m-%dT%H:%M:%SZ) pid=${PID} counts=${counts}"
    if [[ "$mtime" -eq "$last_mtime" ]] && [[ "$mtime" -gt 0 ]]; then
      stall_checks=$((stall_checks + 1))
      if [[ $((stall_checks * POLL_SEC)) -ge $((STALL_MIN * 60)) ]]; then
        echo "## DIGEST_WAIT_STALL no manifest progress for ${STALL_MIN}m — exit 2"
        exit 2
      fi
    else
      stall_checks=0
      last_mtime=$mtime
    fi
  fi
  sleep "$POLL_SEC"
done

echo "## DIGEST_ORCHESTRATOR_EXIT $(date -u +%Y-%m-%dT%H:%M:%SZ) pid=${PID} gone"

export HERMES_HOME
cd "$SCRIPTS"

events_done=$(python3 -c "
import json
from pathlib import Path
p=Path('${RUNTIME}/pipeline_diagnostics_latest.json')
if not p.is_file():
    print(0)
    raise SystemExit(0)
d=json.loads(p.read_text())
print(int(d.get('events_done') or 0))
")

echo "## DIGEST_EVENTS_DONE ${events_done}"
if [[ "$events_done" -le 0 ]]; then
  echo "## DIGEST_ASSEMBLE_SKIPPED events_done=0"
  exit 2
fi

echo "## DIGEST_ASSEMBLE_START"
python3 assemble_digest.py
echo "## DIGEST_ASSEMBLE_RC=$?"

echo "## DIGEST_ASSEMBLY_CASCADE_START"
python3 -c "
from digest_assembly_runner import run_assembly_cascade_subprocess
import sys
sys.exit(run_assembly_cascade_subprocess() or 0)
"
asm_rc=$?
echo "## DIGEST_ASSEMBLY_CASCADE_RC=${asm_rc}"

echo "## DIGEST_EDITORIAL_START"
python3 -c "
from digest_editorial_runner import run_editorial_chain_subprocess
import sys
sys.exit(run_editorial_chain_subprocess() or 0)
"
ed_rc=$?
echo "## DIGEST_EDITORIAL_RC=${ed_rc}"

echo "## DIGEST_DIAGNOSTICS_START"
python3 digest_pipeline_health.py || true
python3 digest_editorial_diagnostics.py || true
python3 kpi_report.py --days 7 || true
echo "## DIGEST_PHASE3_DONE"

if [[ "$CONTROL_12H" -eq 1 ]]; then
  echo "## DIGEST_PAUSE_BEFORE_12H sec=${PAUSE_BEFORE_12H_SEC}"
  sleep "$PAUSE_BEFORE_12H_SEC"
  echo "## DIGEST_CONTROL_12H_START"
  HERMES_DIGEST_WINDOW_HOURS=12 python3 "${HERMES_HOME}/scripts/digest_collect_sources.py"
  echo "## DIGEST_CONTROL_12H_RC=$?"
  python3 digest_pipeline_health.py || true
fi

echo "## DIGEST_WAIT_COMPLETE $(date -u +%Y-%m-%dT%H:%M:%SZ)"
exit "$ed_rc"
