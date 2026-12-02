#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BE_DIR="$ROOT_DIR/BE"

cd "$BE_DIR"

if [[ ! -f ".env" && -f ".env.example" ]]; then
  cp .env.example .env
  echo "[BE] Created BE/.env from BE/.env.example"
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

echo "[BE] Starting FastAPI dev server with --reload on http://${HOST}:${PORT}"

if command -v uv >/dev/null 2>&1; then
  exec uv run uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
elif [[ -x ".venv/bin/uvicorn" ]]; then
  exec .venv/bin/uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
else
  exec uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
fi
