#!/usr/bin/env bash

set -euo pipefail

URL="${1:-https://tass.ru}"
QUERY="${2:-ukraine iran israel russia nato}"
ROOT="/home/maksim/.hermes"
PY="${ROOT}/hermes-agent/venv/bin/python"
FALLBACK="${ROOT}/scripts/hermes_browser_fallback.py"

if [[ ! -x "${PY}" ]]; then
  echo "Python venv not found: ${PY}" >&2
  exit 2
fi

if [[ ! -f "${FALLBACK}" ]]; then
  echo "Fallback script not found: ${FALLBACK}" >&2
  exit 2
fi

export HERMES_BROWSER_HEADLESS=0
export HERMES_BROWSER_SEARCH_QUERY="${HERMES_BROWSER_SEARCH_QUERY:-${QUERY}}"
export HERMES_BROWSER_MAX_LINKS="${HERMES_BROWSER_MAX_LINKS:-8}"
export HERMES_BROWSER_SLOW_MO_MS="${HERMES_BROWSER_SLOW_MO_MS:-250}"
export HERMES_BROWSER_KEEP_OPEN_SEC="${HERMES_BROWSER_KEEP_OPEN_SEC:-8}"

echo "[gui-check] URL=${URL}"
echo "[gui-check] HEADLESS=${HERMES_BROWSER_HEADLESS}"
echo "[gui-check] QUERY=${HERMES_BROWSER_SEARCH_QUERY}"
echo "[gui-check] SLOW_MO_MS=${HERMES_BROWSER_SLOW_MO_MS}"
echo "[gui-check] KEEP_OPEN_SEC=${HERMES_BROWSER_KEEP_OPEN_SEC}"

if [[ -n "${DISPLAY:-}" ]]; then
  exec "${PY}" "${FALLBACK}" "${URL}" "${HERMES_BROWSER_SEARCH_QUERY}"
fi

echo "[gui-check] DISPLAY is not set. Starting under xvfb-run (window won't be physically visible)."
exec xvfb-run -a "${PY}" "${FALLBACK}" "${URL}" "${HERMES_BROWSER_SEARCH_QUERY}"
