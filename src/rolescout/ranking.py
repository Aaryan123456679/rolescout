"""Ranking with score-band tie-breakers.

Primary sort: final_score (banded to 0.01). Within a band the user's tie-break
rules apply, in order:
  1. Location priority      (Bangalore > Hyderabad > Remote-India > ... )
  2. Exception company      (FAANG / global-AI prestige wins here ...)
  3. Compensation (LPA)      ( ... otherwise higher comp beats prestige)
  4. Company quality
  5. Explicit comp > estimated
"""
from __future__ import annotations

from rolescout.classify import is_exception_company
from rolescout.config import Config
from rolescout.models import ScoredJob

_BAND = 2   # decimal places defining a "same score band"


class Ranker:
    def __init__(self, cfg: Config) -> None:
        self._loc_scores = cfg.location_scores

    def _sort_key(self, sj: ScoredJob) -> tuple:
        band = round(sj.final_score, _BAND)
        loc_priority = self._loc_scores.get(sj.location_key, self._loc_scores.get("_default", 0.2))
        exception = 1 if is_exception_company(sj.tier) else 0
        quality = sj.breakdown.company_quality
        explicit = 1 if sj.comp.is_explicit else 0
        # all descending
        return (band, loc_priority, exception, sj.comp.lpa, quality, explicit)

    def rank(self, jobs: list[ScoredJob], limit: int | None = None) -> list[ScoredJob]:
        ordered = sorted(jobs, key=self._sort_key, reverse=True)
        for i, sj in enumerate(ordered, start=1):
            sj.rank = i
        return ordered[:limit] if limit else ordered
