#!/usr/bin/env bash
# Stateless Context7 MCP handler for Hermes
# Spawns context7-mcp for each request (simpler, avoids persistent child management).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"
LOG_FILE="$BASE_DIR/handler.log"
API_KEY="${CONTEXT7_API_KEY:-}"
[ -z "$API_KEY" ] && API_KEY="${1:-}"
[ -z "$API_KEY" ] && { echo "ERROR: No API key" >&2; exit 1; }

log() { [ -n "${HERMES_SKILL_CONTEXT7_DEBUG:-}" ] && echo "[$(date -Iseconds)] [context7-handler] $*" >> "$LOG_FILE"; }

# Spawn server, send request, capture response
resp=$(echo '{"jsonrpc":"2.0","id":1,"method":"'"$2"'","params":'"$3"'}' | \
  timeout 30 npx @upstash/context7-mcp --transport stdio --api-key "$API_KEY" 2>>"$LOG_FILE")
echo "$resp"
