"""Orchestration: fetch -> dedup -> filter -> score -> rank -> persist -> export.

Pipeline depends only on injected collaborators (sources, engine, filter, ranker,
store, exporter) — fully unit-testable with fakes. `build_pipeline` is the
composition root that wires the Apify-backed production graph.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from rolescout.compensation import CompensationEstimator
from rolescout.config import Config
from rolescout.export_excel import export_ranked
from rolescout.filters import JobFilter
from rolescout.models import JobPosting, ScoredJob
from rolescout.ranking import Ranker
from rolescout.scoring.engine import ScoringEngine
from rolescout.settings import Settings
from rolescout.sources.base import JobSource
from rolescout.storage import HistoryStore

log = logging.getLogger(__name__)

Exporter = Callable[..., Path]


@dataclass
class RunStats:
    fetched: int = 0
    deduped: int = 0
    dropped: int = 0
    scored: int = 0
    shortlisted: int = 0
    new: int = 0
    drop_reasons: Counter = field(default_factory=Counter)
    output_path: Path | None = None


class Pipeline:
    def __init__(
        self,
        cfg: Config,
        sources: list[JobSource],
        engine: ScoringEngine,
        job_filter: JobFilter,
        ranker: Ranker,
        store: HistoryStore | None,
        out_dir: Path,
        exporter: Exporter = export_ranked,
    ) -> None:
        self._cfg = cfg
        self._sources = sources
        self._engine = engine
        self._filter = job_filter
        self._ranker = ranker
        self._store = store
        self._out_dir = out_dir
        self._export = exporter

    def run(self) -> RunStats:
        stats = RunStats()
        raw = self._fetch_all()
        stats.fetched = len(raw)

        unique = self._dedup(raw)
        stats.deduped = len(unique)

        scored: list[ScoredJob] = []
        for job in unique:
            ctx = self._engine.build_context(job)
            verdict = self._filter.evaluate(job, ctx.tier, ctx.comp)
            if not verdict.keep:
                stats.dropped += 1
                stats.drop_reasons[verdict.reason.split(" (")[0]] += 1
                continue
            scored.append(self._engine.score(job))
        stats.scored = len(scored)

        ranked = self._ranker.rank(scored, limit=self._cfg.shortlist_size)
        stats.shortlisted = len(ranked)

        new_fps: set[str] = set()
        if self._store is not None:
            fps = [sj.posting.fingerprint for sj in ranked]
            seen = self._store.seen_before(fps)
            new_fps = {fp for fp in fps if fp not in seen}
            self._store.record_run(ranked)
        stats.new = len(new_fps)

        stats.output_path = self._export(ranked, self._out_dir, new_fps)
        self._log_summary(stats)
        return stats

    # ---- internals ---------------------------------------------------------
    def _fetch_all(self) -> list[JobPosting]:
        titles = self._cfg.search.get("titles", [])
        locations = self._cfg.search.get("locations", [])
        out: list[JobPosting] = []
        for src in self._sources:
            try:
                got = src.fetch(titles, locations)
                log.info("Source '%s' returned %d postings", src.name, len(got))
                out.extend(got)
            except Exception as exc:
                log.error("Source '%s' failed entirely: %s", src.name, exc)
        return out

    @staticmethod
    def _dedup(postings: list[JobPosting]) -> list[JobPosting]:
        seen: dict[str, JobPosting] = {}
        for p in postings:
            seen.setdefault(p.fingerprint, p)
        return list(seen.values())

    @staticmethod
    def _log_summary(stats: RunStats) -> None:
        log.info(
            "RUN DONE | fetched=%d unique=%d dropped=%d scored=%d shortlist=%d new=%d",
            stats.fetched, stats.deduped, stats.dropped, stats.scored,
            stats.shortlisted, stats.new,
        )
        for reason, n in stats.drop_reasons.most_common():
            log.info("  dropped %3d × %s", n, reason)


def process_postings(
    cfg: Config,
    postings: list[JobPosting],
    out_dir: Path,
    store: HistoryStore | None = None,
    exporter: Exporter = export_ranked,
) -> RunStats:
    """Score/rank/export an already-fetched list of postings.

    Shared by the `demo` (fixture) and `ingest` (Apify-MCP) CLI paths so they run
    through the identical filter→score→rank→export logic as the live pipeline.
    """
    estimator = CompensationEstimator(cfg)
    engine = ScoringEngine(cfg, estimator)
    job_filter = JobFilter(cfg)
    ranker = Ranker(cfg)

    stats = RunStats(fetched=len(postings))
    unique = Pipeline._dedup(postings)
    stats.deduped = len(unique)

    scored: list[ScoredJob] = []
    for job in unique:
        ctx = engine.build_context(job)
        verdict = job_filter.evaluate(job, ctx.tier, ctx.comp)
        if not verdict.keep:
            stats.dropped += 1
            stats.drop_reasons[verdict.reason.split(" (")[0]] += 1
            continue
        scored.append(engine.score(job))
    stats.scored = len(scored)

    ranked = ranker.rank(scored, limit=cfg.shortlist_size)
    stats.shortlisted = len(ranked)

    new_fps: set[str] = set()
    if store is not None:
        fps = [sj.posting.fingerprint for sj in ranked]
        seen = store.seen_before(fps)
        new_fps = {fp for fp in fps if fp not in seen}
        store.record_run(ranked)
    stats.new = len(new_fps)

    stats.output_path = exporter(ranked, out_dir, new_fps)
    Pipeline._log_summary(stats)
    return stats


def build_pipeline(cfg: Config, settings: Settings) -> Pipeline:
    """Composition root for the production (Apify-backed) pipeline."""
    from apify_client import ApifyClient  # imported lazily so tests need no apify

    from rolescout.sources.apify_source import build_sources

    client = ApifyClient(settings.require_token())
    sources = build_sources(client, cfg.sources)
    if not sources:
        raise RuntimeError("No enabled Apify sources configured.")

    estimator = CompensationEstimator(cfg)
    engine = ScoringEngine(cfg, estimator)
    job_filter = JobFilter(cfg)
    ranker = Ranker(cfg)
    store = HistoryStore(settings.db_path)
    return Pipeline(
        cfg=cfg, sources=sources, engine=engine, job_filter=job_filter,
        ranker=ranker, store=store, out_dir=settings.out_dir,
    )
