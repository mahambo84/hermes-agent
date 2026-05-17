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
CHROMIUM_PROFILE="${CHROMIUM_PROFILE:-${HOME}/.config/chromium/Default}"

echo "## refresh_x_com_storage_state"
echo "Chromium profile: ${CHROMIUM_PROFILE}"
echo "Output: ${OUT}"

if [[ -f "${WEB_RENDER_OUT}" ]] && [[ ! -f "${OUT}" || "${WEB_RENDER_OUT}" -nt "${OUT}" ]]; then
  install -m 600 -D "${WEB_RENDER_OUT}" "${OUT}"
  echo "Copied newer web_render profile -> digest runtime"
fi

if [[ -d "${CHROMIUM_PROFILE}" ]]; then
  if ! "${PY}" "${HERMES_HOME}/digest/scripts/x_export_storage_state.py" \
    --from-chromium "${CHROMIUM_PROFILE}" --copy-web-render; then
    echo "WARN: export from Chromium failed (profile locked or no DISPLAY). Close Chromium and retry." >&2
  fi
else
  echo "WARN: Chromium profile not found: ${CHROMIUM_PROFILE}" >&2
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
  echo "MANUAL: log in to https://x.com in Chromium (${CHROMIUM_PROFILE}), close browser, rerun this script." >&2
  exit 2
fi

echo "OK: x_com storage_state ready for x_ecofinagency, x_africacdc and other X sources."
