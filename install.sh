#!/usr/bin/env bash
# Code Health — install/update hook. Runs at the INSTALLED app path.
# Idempotent. It installs nothing into the gateway's Python: it only checks and reports.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "[code-health] installing at: $APP_DIR"

for cmd in git kiro-cli; do
  if command -v "$cmd" >/dev/null 2>&1; then
    echo "[code-health] $cmd: found"
  else
    echo "[code-health] WARNING: $cmd is not on PATH — runs will fail until it is." >&2
  fi
done

mkdir -p "$APP_DIR/data/runs" "$APP_DIR/data/worktrees"
find "$APP_DIR" -type d -name __pycache__ -prune -exec rm -r {} + 2>/dev/null || true

echo "[code-health] note: the AI-maintainability metric needs radon in the gateway Python,"
echo "[code-health]       and the coverage metric needs coverage in the target's test Python."
echo "[code-health]       The page shows which metrics are available."
echo "[code-health] install complete."
