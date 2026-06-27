# RoleScout

Daily backend / AI-ML job discovery, scoring and ranking pipeline. Pulls live
postings via **Apify** actors (LinkedIn + Indeed), applies hard eligibility
filters, scores every role across seven weighted dimensions, ranks the top 40
with location/compensation tie-breakers, and writes a styled, filterable Excel
workbook — designed to run unattended every morning.

Fully configurable: compensation floor/preferred, location priority, target
titles, technical/growth keyword taxonomies, and a FAANG/global-AI exception
list. All of that lives in `config/config.yaml` (copy it from
`config/config.example.yaml` and fill in your own preferences) — no magic
numbers in code.

## Why it's not a script

- **SOLID layering.** Sources, classification, compensation, filtering, scoring,
  ranking, storage and export are separate modules behind interfaces. Adding a
  new job board = one adapter; adding a scoring dimension = one `Scorer` + a
  weight key. Nothing else changes.
- **Source-agnostic core.** The pipeline depends on a `JobSource` abstraction,
  not on Apify. Swap in another scraper, a CSV, or a mock for tests freely.
- **Transactional dedup.** Each daily run is recorded to SQLite in a single
  atomic transaction (WAL); new-since-last-run roles are flagged in the sheet.
- **Deployment-first.** Env-based secrets, rotating logs, retries with backoff,
  cron-friendly exit codes, Dockerfile + compose.
- **Tested.** 25 unit tests cover salary parsing (multi-currency/range/period),
  filters, scoring ranges, and every tie-break rule.

## Scoring model

Weighted sum (weights in `config.yaml`, must total 1.0):

| Dimension | Weight |
|---|---|
| Technical match | 30% |
| Career growth | 20% |
| Compensation potential | 20% |
| Location preference | 10% |
| Company quality | 10% |
| Interview probability | 5% |
| Competition | 5% |

Plus a small capped **MBA-alignment bonus** (tertiary signal). Within the same
score band the tie-break order is: location priority → FAANG/global-AI prestige
→ higher compensation → company quality → explicit-comp over estimated.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./setup.sh                    # interactive: writes .env and config/config.yaml
```

Or run the steps manually:

```bash
cp .env.example .env                            # then paste your APIFY_TOKEN
cp config/config.example.yaml config/config.yaml  # then fill in your preferences
```

## Usage

```bash
# Validate config
python -m rolescout.cli validate

# Offline smoke test (no token / no network) from a fixture
python -m rolescout.cli demo --fixture fixtures/sample_jobs.json

# Full Apify-backed run -> output/rolescout_YYYY-MM-DD.xlsx
python -m rolescout.cli run
```

Exit codes: `0` ok, `2` config error, `3` runtime error (cron-friendly).

## Daily automation

**Cron (recommended for a hobby box):**

```bash
crontab scripts/crontab.example   # edit the absolute path first
```

**Docker:**

```bash
docker compose build
docker compose run --rm rolescout run
# then schedule that line via host cron at 07:00
```

## Configuration

Everything tunable is in `config/config.yaml`:

- `weights` — scoring weights (validated to sum to 1.0 on load)
- `compensation` — ₹ floor, preferred, FX rates, estimation bands
- `companies` — FAANG / global-AI exception lists, tier-1 products, consultancy
  blocklist
- `exclusions.title_blocklist` — support/QA/sales/intern etc.
- `location_scores` — per-location preference + tie-break order
- `technical_keywords`, `growth_keywords`, `mba_bonus` — taxonomies
- `search` — titles × locations matrix sent to the actors

## Compensation estimation

Salary text is parsed when present (handles `₹35,00,000–50,00,000`, `30 LPA`,
`$150k–200k`, per-month, crore, Indian + Western grouping). When absent, a
`(company-tier × seniority)` band provides an estimate (flagged as such in the
sheet). FAANG / global-AI roles are never excluded for a missing salary.

## Project layout

```
src/rolescout/
  settings.py          env/secrets (pydantic-settings)
  config.py            typed config.yaml access + validation
  models.py            JobPosting, ScoredJob, enums
  sources/             JobSource ABC + Apify adapters (linkedin, indeed)
  classify.py          company tier / seniority / location resolution
  compensation.py      salary parsing + band estimation
  filters.py           hard eligibility gates
  scoring/             Scorer strategies + aggregation engine
  ranking.py           band sort + tie-breakers
  storage.py           SQLite dedup history (transactional)
  export_excel.py      styled ranked workbook
  pipeline.py          orchestration + composition root
  cli.py               run / demo / validate
tests/                 25 unit tests
```

## Security

`APIFY_TOKEN` lives only in `.env` (gitignored). Never commit it. Rotate the
token in the Apify console if it is ever exposed.
