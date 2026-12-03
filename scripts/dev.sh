#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIDS=()
CLEANED_UP=0

stop_process_tree() {
  local pid="$1"
  local signal="${2:-TERM}"

  # Stop direct children first when pkill is available (Linux/macOS/some Git Bash setups)
  if command -v pkill >/dev/null 2>&1; then
    pkill "-$signal" -P "$pid" 2>/dev/null || true
  fi

  # Fallback to process group kill if the child is a process group leader
  kill "-$signal" -- "-$pid" 2>/dev/null || true

  # Finally signal the process itself
  if kill -0 "$pid" 2>/dev/null; then
    kill "-$signal" "$pid" 2>/dev/null || true
  fi
}

cleanup() {
  if [[ "$CLEANED_UP" -eq 1 ]]; then
    return
  fi
  CLEANED_UP=1

  echo ""
  echo "[dev] Stopping Backend and Frontend..."
  for pid in "${PIDS[@]:-}"; do
    [[ -n "$pid" ]] || continue
    stop_process_tree "$pid" TERM
  done

  # Wait briefly for graceful shutdown, then force-kill any remaining processes
  local waited=0
  while [[ "$waited" -lt 5 ]]; do
    local alive=0
    for pid in "${PIDS[@]:-}"; do
      if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        alive=1
        break
      fi
    done
    if [[ "$alive" -eq 0 ]]; then
      break
    fi
    sleep 1
    waited=$((waited + 1))
  done

  for pid in "${PIDS[@]:-}"; do
    [[ -n "$pid" ]] || continue
    if kill -0 "$pid" 2>/dev/null; then
      stop_process_tree "$pid" KILL
    fi
  done

  wait 2>/dev/null || true
}

trap cleanup INT TERM EXIT

"$SCRIPT_DIR/dev-be.sh" &
PIDS+=($!)

"$SCRIPT_DIR/dev-fe.sh" &
PIDS+=($!)

echo "[dev] Backend (:${PORT:-8000}) and Frontend (:3000) are running. Press Ctrl+C to stop both."
wait
