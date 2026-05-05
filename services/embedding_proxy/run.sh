#!/usr/bin/env bash
# Hermes embedding-proxy launcher.
# Используется systemd-юнитом hermes-embedding-proxy.service и для ручных запусков.
set -euo pipefail

SERVICE_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="${SERVICE_DIR}/venv"

if [ ! -x "${VENV}/bin/uvicorn" ]; then
    echo "[*] creating venv ${VENV}"
    python3 -m venv "${VENV}"
    "${VENV}/bin/pip" install -U pip wheel
    "${VENV}/bin/pip" install -r "${SERVICE_DIR}/requirements.txt"
fi

# * Безопасный парсер .env (значения с запятыми/пробелами не интерпретируются как команды).
if [ -f "/home/maksim/.hermes/.env" ]; then
    while IFS='=' read -r raw_key raw_val; do
        case "$raw_key" in
            \#*|"") continue ;;
        esac
        # Удаляем ведущие пробелы и обрамляющие кавычки.
        key="${raw_key# }"
        key="${key% }"
        # Экранируем содержимое value для export через printf.
        val="${raw_val%$'\r'}"
        # shellcheck disable=SC2086
        export "$key=$val"
    done < "/home/maksim/.hermes/.env"
fi

exec "${VENV}/bin/uvicorn" app:app \
    --host "${HERMES_EMBEDDING_PROXY_HOST:-0.0.0.0}" \
    --port "${HERMES_EMBEDDING_PROXY_PORT:-8092}" \
    --app-dir "${SERVICE_DIR}" \
    --no-access-log
