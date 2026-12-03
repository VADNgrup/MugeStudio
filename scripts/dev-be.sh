#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BE_DIR="$ROOT_DIR/BE"

cd "$BE_DIR"

load_dotenv() {
  local env_file="$1"
  [[ -f "$env_file" ]] || return 0

  while IFS= read -r line || [[ -n "$line" ]]; do
    # Strip trailing CR to support CRLF .env files on Windows
    line="${line%$'\r'}"
    # Skip empty lines and comments
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    # Support optional leading "export "
    line="${line#export }"

    if [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      local key="${BASH_REMATCH[1]}"
      local val="${BASH_REMATCH[2]}"
      if [[ "$val" == \"*\" ]]; then
        val="${val#\"}"
        val="${val%\"}"
      elif [[ "$val" == \'*\' ]]; then
        val="${val#\'}"
        val="${val%\'}"
      fi
      # Keep already-set shell environment variables
      if [[ -z "${!key+x}" ]]; then
        export "$key=$val"
      fi
    fi
  done < "$env_file"
}

if [[ ! -f ".env" && -f ".env.example" ]]; then
  cp .env.example .env
  echo "[BE] Created BE/.env from BE/.env.example"
fi

load_dotenv ".env"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

echo "[BE] Starting FastAPI dev server with --reload on http://${HOST}:${PORT}"

if command -v uv >/dev/null 2>&1; then
  exec uv run uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
elif [[ -x ".venv/bin/uvicorn" ]]; then
  exec .venv/bin/uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
elif [[ -x ".venv/Scripts/uvicorn.exe" ]]; then
  exec .venv/Scripts/uvicorn.exe app.main:app --reload --host "$HOST" --port "$PORT"
elif [[ -x ".venv/Scripts/uvicorn" ]]; then
  exec .venv/Scripts/uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
elif command -v uvicorn >/dev/null 2>&1; then
  exec uvicorn app.main:app --reload --host "$HOST" --port "$PORT"
else
  echo "[BE] Error: uvicorn not found. Run 'uv sync' or install dependencies in BE/.venv." >&2
  exit 1
fi
