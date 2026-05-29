#!/usr/bin/env bash
# * Откат env quality rollout v12 к baseline v11 (без отката кода).
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-/home/maksim/.hermes}"
BASELINE="${HERMES_HOME}/digest/config/quality_rollout_baseline.env"
SNAPSHOT="${HERMES_HOME}/digest/runtime/quality_env_snapshot_latest.env"

if [[ ! -f "$BASELINE" ]]; then
  echo "ERROR: missing $BASELINE" >&2
  exit 1
fi

echo "## quality_rollout_rollback: applying baseline from $BASELINE"
set -a
# shellcheck disable=SC1090
source "$BASELINE"
set +a

if [[ -f "$SNAPSHOT" ]]; then
  echo "## note: pre-rollout snapshot exists at $SNAPSHOT"
fi

python3 "${HERMES_HOME}/digest/scripts/quality_rollout_env.py" --apply-baseline 2>/dev/null || true

echo "DIGEST_QUALITY_ROLLOUT_ACTIVE=${DIGEST_QUALITY_ROLLOUT_ACTIVE:-0}"
echo "DIGEST_QUALITY_RAG_SEVERITY=${DIGEST_QUALITY_RAG_SEVERITY:-warn}"
echo "Rollback env applied. Re-run collect/assemble or export vars in your shell/cron."
