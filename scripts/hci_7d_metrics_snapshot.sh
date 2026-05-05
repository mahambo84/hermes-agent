#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="/home/maksim/.hermes"
OUTPUT_DIR="$BASE_DIR/state/hci-7d-metrics"
STATE_FILE="$OUTPUT_DIR/run-count"
DONE_FILE="$OUTPUT_DIR/done"
HERMES_BIN="/home/maksim/.local/bin/hermes"
DAYS_LIMIT=7

mkdir -p "$OUTPUT_DIR"

if [[ -f "$DONE_FILE" ]]; then
  exit 0
fi

run_count=0
if [[ -f "$STATE_FILE" ]]; then
  run_count="$(cat "$STATE_FILE" 2>/dev/null || echo 0)"
fi

if ! [[ "$run_count" =~ ^[0-9]+$ ]]; then
  run_count=0
fi

if (( run_count >= DAYS_LIMIT )); then
  date -u +"%Y-%m-%dT%H:%M:%SZ" > "$DONE_FILE"
  exit 0
fi

run_count=$((run_count + 1))
echo "$run_count" > "$STATE_FILE"

ts_utc="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
day_stamp="$(date -u +"%Y-%m-%d")"
out_file="$OUTPUT_DIR/${day_stamp}-day${run_count}.txt"

{
  echo "snapshot_utc=$ts_utc"
  echo "day_index=$run_count"
  echo "host=$(hostname)"
  echo "provider_hint=custom:lmstudio"
  echo
  "$HERMES_BIN" insights --days 7 || true
} > "$out_file"

if (( run_count >= DAYS_LIMIT )); then
  date -u +"%Y-%m-%dT%H:%M:%SZ" > "$DONE_FILE"
fi
