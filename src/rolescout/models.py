"""Core domain models. Source-agnostic — every JobSource normalizes to these."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class Seniority(str, Enum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"


class CompanyTier(str, Enum):
    FAANG = "faang"
    GLOBAL_AI = "global_ai"
    TIER1_PRODUCT = "tier1_product"
    FUNDED_STARTUP = "funded_startup"
    UNKNOWN = "unknown"
    CONSULTANCY = "consultancy"


class JobPosting(BaseModel):
    """Normalized posting. One canonical shape regardless of source actor."""

    source: str
    external_id: str = ""
    title: str
    company: str
    location: str = ""
    url: str = ""
    description: str = ""
    is_remote: bool = False
    salary_raw: str = ""              # untouched salary text from the source
    posted_at: str = ""              # ISO date if available
    fetched_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def fingerprint(self) -> str:
        """Stable dedup key across sources (company+title+location)."""
        basis = f"{self.company.strip().lower()}|{self.title.strip().lower()}|{self.location.strip().lower()}"
        return hashlib.sha256(basis.encode()).hexdigest()[:16]

    @property
    def text_blob(self) -> str:
        return f" {self.title} \n {self.description} ".lower()


class CompEstimate(BaseModel):
    lpa: float                       # canonical INR lakhs per annum
    is_explicit: bool                # parsed from posting vs heuristic estimate
    basis: str                       # human-readable provenance


class ScoreBreakdown(BaseModel):
    technical_match: float = 0.0
    career_growth: float = 0.0
    compensation_potential: float = 0.0
    location_preference: float = 0.0
    company_quality: float = 0.0
    interview_probability: float = 0.0
    competition: float = 0.0
    mba_bonus: float = 0.0

    def weighted_total(self, weights: dict[str, float]) -> float:
        base = (
            self.technical_match * weights["technical_match"]
            + self.career_growth * weights["career_growth"]
            + self.compensation_potential * weights["compensation_potential"]
            + self.location_preference * weights["location_preference"]
            + self.company_quality * weights["company_quality"]
            + self.interview_probability * weights["interview_probability"]
            + self.competition * weights["competition"]
        )
        return round(min(1.0, base + self.mba_bonus), 6)


class ScoredJob(BaseModel):
    posting: JobPosting
    tier: CompanyTier
    seniority: Seniority
    comp: CompEstimate
    location_key: str                # resolved tie-break key (e.g. "bangalore")
    breakdown: ScoreBreakdown
    final_score: float = 0.0
    rank: int = 0
