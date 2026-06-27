#!/usr/bin/env bash
# Daily runner for cron. Idempotent; safe to re-run.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

# Activate venv if present
if [[ -d ".venv" ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

export LOG_LEVEL="${LOG_LEVEL:-INFO}"

echo "[$(date -Is)] RoleScout daily run starting"
python -m rolescout.cli run
echo "[$(date -Is)] RoleScout daily run finished"
