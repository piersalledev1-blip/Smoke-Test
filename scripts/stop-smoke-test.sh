#!/usr/bin/env bash
set -Eeuo pipefail
STATE="$HOME/.local/state/smoke-test"
for name in frontend backend; do
  file="$STATE/$name.pid"
  if [[ -f "$file" ]]; then
    pid="$(cat "$file" 2>/dev/null || true)"
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
      if [[ "$cmd" == *"Smoke Test"* || "$cmd" == *"smoke_test.main:app"* ]]; then kill "$pid" 2>/dev/null || true; fi
    fi
  fi
done
notify-send "Smoke Test" "Stop requested for app servers." 2>/dev/null || true
