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

from rolescout.config import Config, ConfigError
from rolescout.logging_conf import configure
from rolescout.models import JobPosting
from rolescout.settings import load_settings
from rolescout.sources.apify_source import normalize_items
from rolescout.storage import HistoryStore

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
    from rolescout.pipeline import process_postings

    settings = load_settings()
    cfg = _load_config(args.config or settings.config_path)
    raw = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    postings = [JobPosting(**item) for item in raw]
    stats = process_postings(cfg, postings, Path(args.out or settings.out_dir), store=None)
    print(f"[demo] {stats.fetched} in, {stats.dropped} filtered, "
          f"{stats.shortlisted} ranked -> {stats.output_path}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    """Score/rank raw Apify dataset files (e.g. fetched via the Apify MCP).

    --input SOURCE:PATH  (repeatable). SOURCE in {indeed, linkedin}; PATH is a
    JSON file containing the raw dataset items array from that actor.
    """
    from rolescout.pipeline import process_postings

    settings = load_settings()
    cfg = _load_config(args.config or settings.config_path)

    postings: list[JobPosting] = []
    for spec in args.input:
        if ":" not in spec:
            log.error("Bad --input '%s' (expected SOURCE:PATH)", spec)
            return 2
        source, _, path = spec.partition(":")
        items = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(items, dict) and "items" in items:
            items = items["items"]
        normalized = normalize_items(source.strip(), items)
        log.info("Ingested %d items from %s (%s)", len(normalized), path, source)
        postings.extend(normalized)

    store = None if args.no_store else HistoryStore(settings.db_path)
    stats = process_postings(cfg, postings, Path(args.out or settings.out_dir), store=store)
    print(f"[ingest] {stats.fetched} in, {stats.deduped} unique, {stats.dropped} filtered, "
          f"{stats.shortlisted} ranked ({stats.new} new) -> {stats.output_path}")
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

    i = sub.add_parser("ingest", help="Score raw Apify dataset files (MCP path)")
    i.add_argument("--input", action="append", required=True,
                   metavar="SOURCE:PATH", help="e.g. indeed:/tmp/indeed.json (repeatable)")
    i.add_argument("--out", default=None)
    i.add_argument("--no-store", action="store_true", help="Skip dedup history write")
    i.set_defaults(func=cmd_ingest)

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
