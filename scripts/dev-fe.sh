#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FE_DIR="$ROOT_DIR/FE"

cd "$FE_DIR"

if ! command -v npm >/dev/null 2>&1; then
  echo "[FE] Error: npm not found. Please install Node.js and npm." >&2
  exit 1
fi

if [[ ! -f ".env.local" && -f ".env.example" ]]; then
  cp .env.example .env.local
  echo "[FE] Created FE/.env.local from FE/.env.example"
fi

if [[ ! -d "node_modules" ]]; then
  echo "[FE] Installing dependencies..."
  npm install
fi

echo "[FE] Starting Next.js dev server (HMR reload) on http://localhost:3000"
exec npm run dev
