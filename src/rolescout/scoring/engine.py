"""Scoring engine: builds context, runs all scorers, aggregates a ScoredJob.

Depends on abstractions (Scorer list, estimator) injected at construction —
no hard-coded scorer set, so tests can inject fakes (Dependency Inversion).
"""
from __future__ import annotations

from rolescout.classify import (
    classify_company,
    infer_seniority,
    resolve_location_key,
)
from rolescout.compensation import CompensationEstimator
from rolescout.config import Config
from rolescout.models import JobPosting, ScoreBreakdown, ScoredJob
from rolescout.scoring.base import Scorer, ScoringContext
from rolescout.scoring.dimensions import default_scorers, _count_hits


class ScoringEngine:
    def __init__(
        self,
        cfg: Config,
        estimator: CompensationEstimator,
        scorers: list[Scorer] | None = None,
    ) -> None:
        self._cfg = cfg
        self._estimator = estimator
        self._scorers = scorers if scorers is not None else default_scorers()
        self._weights = cfg.weights
        self._validate_scorer_coverage()

    def _validate_scorer_coverage(self) -> None:
        covered = {s.dimension for s in self._scorers}
        missing = set(self._weights) - covered
        if missing:
            raise ValueError(f"No scorer for weighted dimension(s): {sorted(missing)}")

    def build_context(self, job: JobPosting) -> ScoringContext:
        tier = classify_company(job.company, self._cfg)
        seniority = infer_seniority(job.title, job.description)
        comp = self._estimator.estimate(job, tier, seniority)
        loc_key = resolve_location_key(job.location, job.is_remote, self._cfg)
        return ScoringContext(
            job=job, tier=tier, seniority=seniority, comp=comp,
            location_key=loc_key, cfg=self._cfg,
        )

    def score(self, job: JobPosting) -> ScoredJob:
        ctx = self.build_context(job)
        breakdown = ScoreBreakdown()
        for scorer in self._scorers:
            setattr(breakdown, scorer.dimension, round(scorer.score(ctx), 6))
        breakdown.mba_bonus = self._mba_bonus(ctx)
        final = breakdown.weighted_total(self._weights)
        return ScoredJob(
            posting=job, tier=ctx.tier, seniority=ctx.seniority, comp=ctx.comp,
            location_key=ctx.location_key, breakdown=breakdown, final_score=final,
        )

    def _mba_bonus(self, ctx: ScoringContext) -> float:
        mb = self._cfg.mba_bonus
        if not mb.get("enabled"):
            return 0.0
        hits = _count_hits(ctx.job.text_blob, mb.get("keywords", []))
        max_b = float(mb.get("max_bonus", 0.0))
        if hits >= 2:
            return max_b
        if hits == 1:
            return round(max_b / 2, 6)
        return 0.0
