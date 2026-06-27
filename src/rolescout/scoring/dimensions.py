"""Concrete scoring dimensions. Each is independently testable and tunable."""
from __future__ import annotations

from rolescout.models import CompanyTier, Seniority
from rolescout.scoring.base import Scorer, ScoringContext

_HIGH, _MED, _LOW = 3.0, 2.0, 1.0
_TECH_SATURATION = 12.0      # weighted points -> full score

_NICHE_TERMS = (
    "distributed", "golang", " go ", "rust", "kafka", "concurrency",
    "systems", "low latency", "high throughput", "infrastructure",
    "compiler", "scheduler", "vector", "inference",
)


def _count_hits(blob: str, terms: list[str]) -> int:
    return sum(1 for t in terms if t.lower() in blob)


class TechnicalMatchScorer(Scorer):
    dimension = "technical_match"

    def score(self, ctx: ScoringContext) -> float:
        blob = ctx.job.text_blob
        kw = ctx.cfg.technical_keywords
        raw = (
            _count_hits(blob, kw.get("high", [])) * _HIGH
            + _count_hits(blob, kw.get("medium", [])) * _MED
            + _count_hits(blob, kw.get("low", [])) * _LOW
        )
        return self.clamp(raw / _TECH_SATURATION)


class CareerGrowthScorer(Scorer):
    dimension = "career_growth"

    def score(self, ctx: ScoringContext) -> float:
        blob = ctx.job.text_blob
        gk = ctx.cfg.growth_keywords
        s = 0.5
        s += 0.07 * _count_hits(blob, gk.get("positive", []))
        s -= 0.10 * _count_hits(blob, gk.get("negative", []))
        if ctx.seniority == Seniority.SENIOR:
            s += 0.15
        elif ctx.seniority == Seniority.JUNIOR:
            s -= 0.05
        if ctx.tier in (CompanyTier.FAANG, CompanyTier.GLOBAL_AI, CompanyTier.TIER1_PRODUCT):
            s += 0.1
        return self.clamp(s)


class CompensationPotentialScorer(Scorer):
    dimension = "compensation_potential"

    def score(self, ctx: ScoringContext) -> float:
        comp = ctx.cfg.compensation
        floor = float(comp["min_acceptable_lpa"])
        pref = float(comp["preferred_lpa"])
        lpa = ctx.comp.lpa

        if lpa <= floor:
            s = 0.40
        elif lpa <= pref:
            s = 0.40 + 0.35 * (lpa - floor) / max(1e-6, pref - floor)
        else:
            s = 0.75 + 0.25 * min(1.0, (lpa - pref) / pref)

        if not ctx.comp.is_explicit:
            s *= 0.90      # uncertainty discount for heuristic estimates
        if ctx.tier in (CompanyTier.FAANG, CompanyTier.GLOBAL_AI):
            s = max(s, 0.85)   # long-term value floor
        return self.clamp(s)


class LocationPreferenceScorer(Scorer):
    dimension = "location_preference"

    def score(self, ctx: ScoringContext) -> float:
        scores = ctx.cfg.location_scores
        return self.clamp(scores.get(ctx.location_key, scores.get("_default", 0.2)))


class CompanyQualityScorer(Scorer):
    dimension = "company_quality"
    _MAP = {
        CompanyTier.FAANG: 1.0,
        CompanyTier.GLOBAL_AI: 1.0,
        CompanyTier.TIER1_PRODUCT: 0.80,
        CompanyTier.FUNDED_STARTUP: 0.55,
        CompanyTier.UNKNOWN: 0.40,
        CompanyTier.CONSULTANCY: 0.15,
    }

    def score(self, ctx: ScoringContext) -> float:
        return self._MAP.get(ctx.tier, 0.4)


class InterviewProbabilityScorer(Scorer):
    """Early-career candidate: junior/mid roles more attainable than senior."""

    dimension = "interview_probability"

    def score(self, ctx: ScoringContext) -> float:
        s = 0.6
        s += {Seniority.JUNIOR: 0.25, Seniority.MID: 0.10, Seniority.SENIOR: -0.20}[ctx.seniority]
        s += {
            CompanyTier.FAANG: -0.15,
            CompanyTier.GLOBAL_AI: -0.15,
            CompanyTier.TIER1_PRODUCT: -0.05,
            CompanyTier.FUNDED_STARTUP: 0.05,
            CompanyTier.UNKNOWN: 0.10,
            CompanyTier.CONSULTANCY: 0.15,
        }[ctx.tier]
        return self.clamp(s)


class CompetitionScorer(Scorer):
    """Higher score = LESS contested (better for the candidate)."""

    dimension = "competition"

    def score(self, ctx: ScoringContext) -> float:
        s = 0.55
        if ctx.location_key == "remote-worldwide":
            s -= 0.20
        elif ctx.location_key == "remote-india":
            s -= 0.10
        elif ctx.location_key in ("bangalore", "bengaluru", "hyderabad"):
            s += 0.10
        if ctx.tier in (CompanyTier.FAANG, CompanyTier.GLOBAL_AI):
            s -= 0.20
        if _count_hits(ctx.job.text_blob, list(_NICHE_TERMS)) >= 2:
            s += 0.15      # niche infra roles have smaller applicant pools
        return self.clamp(s)


def default_scorers() -> list[Scorer]:
    return [
        TechnicalMatchScorer(),
        CareerGrowthScorer(),
        CompensationPotentialScorer(),
        LocationPreferenceScorer(),
        CompanyQualityScorer(),
        InterviewProbabilityScorer(),
        CompetitionScorer(),
    ]
