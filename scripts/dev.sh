#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIDS=()

cleanup() {
  echo ""
  echo "[dev] Stopping Backend and Frontend..."
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}

trap cleanup INT TERM EXIT

"$SCRIPT_DIR/dev-be.sh" &
PIDS+=($!)

"$SCRIPT_DIR/dev-fe.sh" &
PIDS+=($!)

echo "[dev] Backend (:8000) and Frontend (:3000) are running. Press Ctrl+C to stop both."
wait
