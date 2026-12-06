#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"
PY="$ROOT/backend/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Backend virtual environment not found. Create it and install backend/requirements.txt first." >&2
  exit 1
fi
"$PY" -m uvicorn smoke_test.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
cleanup(){ kill "$API_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
cd "$ROOT/frontend"
npm run dev
