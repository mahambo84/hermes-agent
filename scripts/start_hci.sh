#!/usr/bin/env bash
set -euo pipefail

HCI_DIR="/home/maksim/.hermes/hermes-control-interface"
NODE_BIN_DIR="/home/maksim/.hermes/.local-node/node-v22.12.0-linux-x64/bin"
LOG_FILE="/home/maksim/.hermes/logs/hci.log"
PORT="10272"

if ss -ltn | rg -q ":${PORT} "; then
  exit 0
fi

cd "$HCI_DIR"
export PATH="${NODE_BIN_DIR}:$PATH"
nohup node server.js >> "$LOG_FILE" 2>&1
