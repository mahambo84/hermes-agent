#!/usr/bin/env bash
# * Синхронизация Playwright storage_state для X.com (все social_browser с storage_state_key: x_com).
set -euo pipefail

HERMES_HOME="${HERMES_HOME:-/home/maksim/.hermes}"
PY="${HERMES_HOME}/hermes-agent/venv/bin/python"
if [[ ! -x "$PY" ]]; then
  PY="python3"
fi

OUT="${HERMES_HOME}/digest/runtime/browser_sessions/x_com_storage_state.json"
WEB_RENDER_OUT="${HERMES_HOME}/services/web_render/profiles/x.com.state.json"
CHROMIUM_PROFILE="${CHROMIUM_PROFILE:-${HOME}/.config/chromium}"
X_HERMES_PROFILE="${HERMES_HOME}/digest/runtime/browser_sessions/chromium_x_profile"
EXPORT_PY="${HERMES_HOME}/digest/scripts/x_export_storage_state.py"

echo "## refresh_x_com_storage_state"
echo "Chromium profile: ${CHROMIUM_PROFILE}"
echo "Hermes X profile: ${X_HERMES_PROFILE}"
echo "Output: ${OUT}"

if [[ -f "${WEB_RENDER_OUT}" ]] && [[ ! -f "${OUT}" || "${WEB_RENDER_OUT}" -nt "${OUT}" ]]; then
  install -m 600 -D "${WEB_RENDER_OUT}" "${OUT}"
  echo "Copied newer web_render profile -> digest runtime"
fi

chromium_logged_in=$("${PY}" -c "
from pathlib import Path
import sys
sys.path.insert(0, '${HERMES_HOME}/digest/scripts')
from x_export_storage_state import chromium_profile_has_auth_token
print('true' if chromium_profile_has_auth_token(Path('${CHROMIUM_PROFILE}')) else 'false')
")
echo "chromium_x_logged_in: ${chromium_logged_in}"

export_rc=0
if [[ "${chromium_logged_in}" == "true" ]] && [[ -d "${CHROMIUM_PROFILE}" ]]; then
  echo "Export from system Chromium (logged in)..."
  "${PY}" "${EXPORT_PY}" --from-chromium "${CHROMIUM_PROFILE}" --copy-web-render || export_rc=$?
elif [[ -d "${X_HERMES_PROFILE}" ]]; then
  echo "Export from Hermes X profile..."
  "${PY}" "${EXPORT_PY}" --from-chromium "${X_HERMES_PROFILE}" --copy-web-render || export_rc=$?
elif [[ -d "${CHROMIUM_PROFILE}" ]]; then
  echo "Export from system Chromium (guest session; auth_token likely missing)..."
  "${PY}" "${EXPORT_PY}" --from-chromium "${CHROMIUM_PROFILE}" --copy-web-render || export_rc=$?
fi

if [[ "${export_rc}" -eq 1 ]]; then
  echo "WARN: Playwright export error (Chromium running? Close all windows and retry)." >&2
elif [[ "${export_rc}" -eq 2 ]]; then
  echo "NOTE: export finished but auth_token is missing." >&2
fi

AUTH_OK=$("${PY}" -c "
import json, sys
from pathlib import Path
p = Path('${OUT}')
if not p.is_file():
    sys.exit(1)
names = {c.get('name') for c in json.loads(p.read_text()).get('cookies', []) if isinstance(c, dict)}
sys.exit(0 if 'auth_token' in names else 2)
" && echo true || echo false)

echo "auth_token_present: ${AUTH_OK}"
if [[ "${AUTH_OK}" != "true" ]]; then
  echo "" >&2
  echo "NOT LOGGED IN TO X.COM." >&2
  echo "Option A — Hermes profile (run in terminal, press Enter when done):" >&2
  echo "  DISPLAY=:0 ${PY} ${EXPORT_PY} --login" >&2
  echo "Option B — your Chromium: log in at https://x.com, close browser, then:" >&2
  echo "  bash ${HERMES_HOME}/digest/scripts/refresh_x_com_storage_state.sh" >&2
  exit 2
fi

echo "OK: x_com storage_state ready for x_ecofinagency, x_africacdc and other X sources."
