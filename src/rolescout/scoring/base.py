"""Scoring strategy interface.

Each dimension is an independent Scorer (Single Responsibility). The engine
composes them (Open/Closed: add a dimension by adding a Scorer + a weight key,
no engine edits). Every scorer returns a normalized [0, 1] sub-score.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from rolescout.config import Config
from rolescout.models import CompanyTier, CompEstimate, JobPosting, Seniority


@dataclass(frozen=True)
class ScoringContext:
    job: JobPosting
    tier: CompanyTier
    seniority: Seniority
    comp: CompEstimate
    location_key: str
    cfg: Config


class Scorer(ABC):
    #: must match a key in config `weights`
    dimension: str

    @abstractmethod
    def score(self, ctx: ScoringContext) -> float:
        """Return a sub-score in [0, 1]."""
        raise NotImplementedError

    @staticmethod
    def clamp(x: float) -> float:
        return max(0.0, min(1.0, x))
