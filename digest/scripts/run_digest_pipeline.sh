#!/usr/bin/env bash
# ============================================================================
# run_digest_pipeline.sh — cron-обёртка для run_digest_pipeline.py
#
# Назначение:
#   * cron-окружение бедное (нет HOME, $PATH, locale, .env), поэтому всё
#     задаём явно;
#   * flock не даёт второму экземпляру стартовать, если предыдущий ещё работает;
#   * лог-файл per-run + ротация старых;
#   * exit-code пробрасывается обратно в cron (для MAILTO в случае ошибки).
#
# Использование:
#   run_digest_pipeline.sh daily
#   run_digest_pipeline.sh weekly
#   run_digest_pipeline.sh daily --dry-run-email      # доп. флаги пробрасываются
# ============================================================================

set -u
set -o pipefail

MODE="${1:-}"
shift || true
EXTRA_ARGS=("$@")

# * Режим «максимальное задействование LLM» по умолчанию:
# *   - DIGEST_PIPELINE_BACKEND=hermes_delegate        → многоагентный оркестратор через delegate_task
# *   - DIGEST_ENABLE_MULTI_AGENT=1                    → не отключать оркестратор
# *   - HERMES_DIGEST_ENABLE_EMBEDDING=1               → включить VectorSubagentEmbedder
# *   - DIGEST_EDITORIAL_CHAIN_MULTI_LLM=1             → включить тройную редакционную цепочку
# *   - DIGEST_DELEGATE_PROFILE_HOMES=1                → leaf-делегирование в профили (infocollector/analyst/validator)
export DIGEST_PIPELINE_BACKEND="${DIGEST_PIPELINE_BACKEND:-hermes_delegate}"
export DIGEST_ENABLE_MULTI_AGENT="${DIGEST_ENABLE_MULTI_AGENT:-1}"
export HERMES_DIGEST_ENABLE_EMBEDDING="${HERMES_DIGEST_ENABLE_EMBEDDING:-1}"
export DIGEST_EDITORIAL_CHAIN_MULTI_LLM="${DIGEST_EDITORIAL_CHAIN_MULTI_LLM:-1}"
export DIGEST_DELEGATE_PROFILE_HOMES="${DIGEST_DELEGATE_PROFILE_HOMES:-1}"

# * Пошаговый безопасный свитч на единый embedding-контур:
# *  - default: text-embedding-mxbai-embed-large-v1 через local embedding-proxy (:8092)
# *  - rollback: HERMES_DIGEST_EMBEDDING_LEGACY=1 (вернёт qwen3-embedding-4b/endpoint)
if [[ "${HERMES_DIGEST_EMBEDDING_LEGACY:-0}" == "1" ]]; then
    export HERMES_EMBEDDING_MODEL="${HERMES_EMBEDDING_MODEL:-qwen3-embedding-4b}"
    export HERMES_EMBEDDING_BASE_URL="${HERMES_EMBEDDING_BASE_URL:-http://127.0.0.1:8092/v1}"
else
    export HERMES_EMBEDDING_MODEL="${HERMES_EMBEDDING_MODEL:-text-embedding-mxbai-embed-large-v1}"
    export HERMES_EMBEDDING_BASE_URL="${HERMES_EMBEDDING_BASE_URL:-http://127.0.0.1:8092/v1}"
fi
export HERMES_EMBEDDING_TIMEOUT_SEC="${HERMES_EMBEDDING_TIMEOUT_SEC:-20}"
export HERMES_EMBEDDING_RETRIES="${HERMES_EMBEDDING_RETRIES:-2}"

# * Operational catalog (~117): RSS + TG + X + aggregators, без websites.
export HERMES_DIGEST_SOURCES_FILE="${HERMES_DIGEST_SOURCES_FILE:-/home/maksim/.hermes/digest/sources_operational_full.yaml}"
export HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC="${HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC:-0}"
export HERMES_DIGEST_STAGE_BUDGET_RSS_SEC="${HERMES_DIGEST_STAGE_BUDGET_RSS_SEC:-120}"
export HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC="${HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC:-300}"
export HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC="${HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC:-300}"
export HERMES_DIGEST_TG_POSTS_PER_CHANNEL="${HERMES_DIGEST_TG_POSTS_PER_CHANNEL:-12}"
export HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC="${HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC:-900}"
export HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC="${HERMES_DIGEST_STAGE_BUDGET_FALLBACK_SEC:-120}"
export DIGEST_COLLECT_TIMEOUT_SEC="${DIGEST_COLLECT_TIMEOUT_SEC:-3600}"
export HERMES_RSS_MAX_WORKERS="${HERMES_RSS_MAX_WORKERS:-6}"
export HERMES_WEBSITES_MAX_WORKERS="${HERMES_WEBSITES_MAX_WORKERS:-8}"
export HERMES_SOCIAL_BROWSER_MAX_WORKERS="${HERMES_SOCIAL_BROWSER_MAX_WORKERS:-6}"
if [[ "$MODE" == "weekly" ]]; then
  export HERMES_DIGEST_STAGE_BUDGET_RSS_SEC="${HERMES_DIGEST_STAGE_BUDGET_RSS_SEC:-150}"
  export HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC="${HERMES_DIGEST_STAGE_BUDGET_WEBSITES_SEC:-360}"
  export HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC="${HERMES_DIGEST_STAGE_BUDGET_TELEGRAM_SEC:-360}"
  export HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC="${HERMES_DIGEST_STAGE_BUDGET_SOCIAL_BROWSER_SEC:-1200}"
  export DIGEST_COLLECT_TIMEOUT_SEC="${DIGEST_COLLECT_TIMEOUT_SEC:-4200}"
fi

# * Таймаут subprocess collect_sources: по умолчанию считает run_digest_pipeline.py из
# * HERMES_DIGEST_STAGE_BUDGET_* и HERMES_LLM_SELECTION_MAX_STAGE_SEC. Явный потолок:
# *   export DIGEST_COLLECT_TIMEOUT_SEC=7200
# * Таймаут multi_agent: считается по evidence (число событий) и DIGEST_PROFILE_DELEGATE_TIMEOUT_SEC;
# *   export DIGEST_MULTI_AGENT_TIMEOUT_SEC=7200
# * Чтобы разрешить значения ниже автооценки (отладка): DIGEST_*_TIMEOUT_ALLOW_BELOW_ESTIMATE=1

# * Оркестратор evidence→assessments включён по умолчанию в run_digest_pipeline.py.
# * DIGEST_ENABLE_MULTI_AGENT=0 → явно отключить (--no-multi-agent-pipeline).
SCRIPT_EXTRA=(--digest-pipeline-backend "${DIGEST_PIPELINE_BACKEND}")
if [[ "${DIGEST_ENABLE_MULTI_AGENT}" == "0" ]]; then
    SCRIPT_EXTRA+=(--no-multi-agent-pipeline)
fi

if [[ "$MODE" != "daily" && "$MODE" != "weekly" ]]; then
    echo "[run_digest_pipeline.sh] usage: $0 {daily|weekly} [--dry-run-email] [...]" >&2
    exit 64
fi

# * Базовое окружение для cron (HOME, PATH, locale, TZ).
export HOME="/home/maksim"
export PATH="/home/maksim/.hermes/hermes-agent/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LANG="ru_RU.UTF-8"
export LC_ALL="ru_RU.UTF-8"
export TZ="Europe/Moscow"

HERMES_ROOT="/home/maksim/.hermes"
# * TELEGRAM_API_ID / TELEGRAM_API_HASH и прочие секреты — в ${HERMES_ROOT}/.env;
# * run_digest_pipeline.py подгружает их через digest_collect_env.apply_collect_env().
DIGEST_ROOT="${HERMES_ROOT}/digest"
SCRIPTS_DIR="${DIGEST_ROOT}/scripts"
LOG_DIR="${DIGEST_ROOT}/runtime/digest_runs"
LOCK_DIR="${DIGEST_ROOT}/runtime/locks"
VENV_PYTHON="${HERMES_ROOT}/hermes-agent/venv/bin/python"

mkdir -p "${LOG_DIR}" "${LOCK_DIR}"

TS="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_FILE="${LOG_DIR}/cron_${MODE}_${TS}.log"
LOCK_FILE="${LOCK_DIR}/digest_pipeline_${MODE}.lock"

# * Ротация: храним последние 60 cron-логов на режим.
ls -1t "${LOG_DIR}"/cron_${MODE}_*.log 2>/dev/null | tail -n +61 | xargs -r rm -f --

# * flock(8) — non-blocking; если предыдущий экземпляр ещё работает, выходим без ошибки в cron.
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    echo "[$(date -u +%FT%TZ)] previous ${MODE} run still in progress; skipping" \
        | tee -a "${LOG_FILE}"
    exit 0
fi

PYTHON_BIN="${VENV_PYTHON}"
if [[ ! -x "${PYTHON_BIN}" ]]; then
    PYTHON_BIN="/usr/bin/python3"
fi

{
    echo "[$(date -u +%FT%TZ)] ===== cron-wrapper START mode=${MODE} pid=$$ ====="
    echo "[$(date -u +%FT%TZ)] python=${PYTHON_BIN}  HOME=${HOME}  TZ=${TZ}"
    "${PYTHON_BIN}" "${SCRIPTS_DIR}/run_digest_pipeline.py" \
        --mode "${MODE}" \
        --python "${PYTHON_BIN}" \
        "${SCRIPT_EXTRA[@]}" \
        "${EXTRA_ARGS[@]}"
    RC=$?
    echo "[$(date -u +%FT%TZ)] ===== cron-wrapper END mode=${MODE} rc=${RC} ====="
    exit ${RC}
} 2>&1 | tee -a "${LOG_FILE}"

exit "${PIPESTATUS[0]}"
