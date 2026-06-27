"""CLI entrypoint.

Commands:
  run         Full Apify-backed daily run (fetch -> rank -> Excel).
  demo        Offline run from a JSON fixture (no token, no network).
  validate    Load + validate config and exit.

Exit codes: 0 ok, 2 config error, 3 runtime/run error (cron-friendly).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from rolescout.compensation import CompensationEstimator
from rolescout.config import Config, ConfigError
from rolescout.export_excel import export_ranked
from rolescout.filters import JobFilter
from rolescout.logging_conf import configure
from rolescout.models import JobPosting
from rolescout.ranking import Ranker
from rolescout.scoring.engine import ScoringEngine
from rolescout.settings import load_settings

log = logging.getLogger("rolescout.cli")


def _load_config(path: Path) -> Config:
    return Config.load(path)


def cmd_run(args: argparse.Namespace) -> int:
    from rolescout.pipeline import build_pipeline

    settings = load_settings()
    cfg = _load_config(args.config or settings.config_path)
    pipeline = build_pipeline(cfg, settings)
    stats = pipeline.run()
    print(f"Done. Shortlisted {stats.shortlisted} roles "
          f"({stats.new} new) -> {stats.output_path}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    settings = load_settings()
    cfg = _load_config(args.config or settings.config_path)
    fixture = Path(args.fixture)
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    postings = [JobPosting(**item) for item in raw]

    estimator = CompensationEstimator(cfg)
    engine = ScoringEngine(cfg, estimator)
    jfilter = JobFilter(cfg)
    ranker = Ranker(cfg)

    kept = []
    dropped = 0
    for job in postings:
        ctx = engine.build_context(job)
        if not jfilter.evaluate(job, ctx.tier, ctx.comp).keep:
            dropped += 1
            continue
        kept.append(engine.score(job))
    ranked = ranker.rank(kept, limit=cfg.shortlist_size)
    out = export_ranked(ranked, args.out or settings.out_dir,
                        new_fingerprints={sj.posting.fingerprint for sj in ranked})
    print(f"[demo] {len(postings)} in, {dropped} filtered, "
          f"{len(ranked)} ranked -> {out}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    settings = load_settings()
    cfg = _load_config(args.config or settings.config_path)
    print(f"Config OK. Weights sum to 1.0; {len(cfg.sources)} source(s); "
          f"shortlist={cfg.shortlist_size}.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rolescout", description="Daily job ranker.")
    p.add_argument("--config", type=Path, default=None, help="Path to config.yaml")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="Full Apify-backed run").set_defaults(func=cmd_run)

    d = sub.add_parser("demo", help="Offline run from JSON fixture")
    d.add_argument("--fixture", default="fixtures/sample_jobs.json")
    d.add_argument("--out", default=None)
    d.set_defaults(func=cmd_demo)

    sub.add_parser("validate", help="Validate config").set_defaults(func=cmd_validate)
    return p


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    configure(settings.log_level)
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        log.error("Config error: %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        log.exception("Run failed: %s", exc)
        return 3


if __name__ == "__main__":
    sys.exit(main())
