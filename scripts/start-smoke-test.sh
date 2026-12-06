#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_URL="http://127.0.0.1:8000/api/health"
APP_URL="http://127.0.0.1:5173"
STATE="$HOME/.local/state/smoke-test"
mkdir -p "$STATE"
API_LOG="$STATE/backend.log"
WEB_LOG="$STATE/frontend.log"
fail() { zenity --error --title="Smoke Test" --text="$1" 2>/dev/null || notify-send "Smoke Test" "$1" 2>/dev/null || echo "$1" >&2; exit 1; }
if ! curl -fsS --max-time 2 "$API_URL" >/dev/null 2>&1; then
  if curl -sS --max-time 2 http://127.0.0.1:8000/ >/dev/null 2>&1; then fail "Port 8000 is already in use by another service. Close it, then open Smoke Test again."; fi
  [[ -x "$ROOT/backend/.venv/bin/python" ]] || fail "The Python environment is missing. See the project setup notes."
  (cd "$ROOT/backend"; nohup "$ROOT/backend/.venv/bin/python" -m uvicorn smoke_test.main:app --host 127.0.0.1 --port 8000 >>"$API_LOG" 2>&1 </dev/null & echo $! > "$STATE/backend.pid")
  ready=0
  for _ in $(seq 1 30); do if curl -fsS --max-time 2 "$API_URL" >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
  [[ "$ready" == 1 ]] || fail "The backend did not start. Check $API_LOG."
fi
if ! curl -fsS --max-time 2 "$APP_URL" >/dev/null 2>&1; then
  if curl -sS --max-time 2 http://127.0.0.1:5173/ >/dev/null 2>&1; then fail "Port 5173 is already in use by another service. Close it, then open Smoke Test again."; fi
  [[ -x "$ROOT/frontend/node_modules/.bin/vite" ]] || fail "Frontend dependencies are missing. Run npm install in the frontend folder."
  (cd "$ROOT/frontend"; nohup npm run dev -- --host 127.0.0.1 >>"$WEB_LOG" 2>&1 </dev/null & echo $! > "$STATE/frontend.pid")
  ready=0
  for _ in $(seq 1 30); do if curl -fsS --max-time 2 "$APP_URL" >/dev/null 2>&1; then ready=1; break; fi; sleep 1; done
  [[ "$ready" == 1 ]] || fail "The frontend did not start. Check $WEB_LOG."
fi
CHROME="$HOME/.local/bin/google-chrome"
if [[ ! -x "$CHROME" ]]; then
  CHROME="$HOME/.local/opt/chromium/chrome"
fi
[[ -x "$CHROME" ]] || fail "Google Chrome was not found at the expected installation paths."
"$CHROME" --new-window "$APP_URL" >/dev/null 2>&1 &

notify-send "Smoke Test is ready" "Frontend and local API are running." 2>/dev/null || true
