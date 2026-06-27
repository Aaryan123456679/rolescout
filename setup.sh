#!/usr/bin/env bash
# Interactive first-run setup. Idempotent; safe to re-run (won't clobber an
# existing .env or config/config.yaml unless you opt in).
#
# Writes your own values into:
#   .env                  (secrets/paths — copied from .env.example)
#   config/config.yaml    (domain preferences — copied from config/config.example.yaml)
#
# Both files are gitignored: your personal values never get committed.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

ENV_FILE=".env"
CONFIG_FILE="config/config.yaml"

ask() {
  local prompt="$1" default="$2" reply
  read -r -p "$prompt [$default]: " reply || true
  echo "${reply:-$default}"
}

# ---- .env -------------------------------------------------------------------
if [[ -f "$ENV_FILE" ]]; then
  echo "[setup] $ENV_FILE already exists, leaving it alone."
else
  cp .env.example "$ENV_FILE"
  echo "[setup] Created $ENV_FILE from .env.example"
fi

apify_token=$(ask "Apify API token (console.apify.com/account/integrations)" "")
if [[ -n "$apify_token" ]]; then
  if grep -q '^APIFY_TOKEN=' "$ENV_FILE"; then
    sed -i.bak "s|^APIFY_TOKEN=.*|APIFY_TOKEN=${apify_token}|" "$ENV_FILE" && rm -f "${ENV_FILE}.bak"
  else
    echo "APIFY_TOKEN=${apify_token}" >> "$ENV_FILE"
  fi
  echo "[setup] APIFY_TOKEN written to $ENV_FILE"
else
  echo "[setup] Skipped APIFY_TOKEN — edit $ENV_FILE manually before running 'rolescout run'."
fi

# ---- config/config.yaml ------------------------------------------------------
if [[ -f "$CONFIG_FILE" ]]; then
  echo "[setup] $CONFIG_FILE already exists, leaving it alone."
else
  cp config/config.example.yaml "$CONFIG_FILE"
  echo "[setup] Created $CONFIG_FILE from config/config.example.yaml"
fi

echo
echo "[setup] A few quick preferences (you can fine-tune everything else by"
echo "        editing $CONFIG_FILE directly):"
min_lpa=$(ask "Minimum acceptable compensation (INR LPA)" "0")
pref_lpa=$(ask "Preferred compensation (INR LPA)" "0")
titles=$(ask "Target job titles, comma-separated" "")
locations=$(ask "Target locations, comma-separated" "")

python3 - "$CONFIG_FILE" "$min_lpa" "$pref_lpa" "$titles" "$locations" <<'PY'
import sys
import yaml

path, min_lpa, pref_lpa, titles, locations = sys.argv[1:6]

with open(path, encoding="utf-8") as fh:
    cfg = yaml.safe_load(fh)

cfg.setdefault("compensation", {})["min_acceptable_lpa"] = float(min_lpa)
cfg["compensation"]["preferred_lpa"] = float(pref_lpa)

if titles.strip():
    cfg.setdefault("search", {})["titles"] = [t.strip() for t in titles.split(",") if t.strip()]
if locations.strip():
    cfg.setdefault("search", {})["locations"] = [l.strip() for l in locations.split(",") if l.strip()]

with open(path, "w", encoding="utf-8") as fh:
    yaml.dump(cfg, fh, default_flow_style=False, sort_keys=False, allow_unicode=True)
PY

echo
echo "[setup] Done. Review $CONFIG_FILE for the remaining placeholders"
echo "        (technical_keywords, location_scores, companies, etc.), then run:"
echo "          python -m rolescout.cli validate"
