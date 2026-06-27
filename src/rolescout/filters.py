"""Hard filters applied before scoring.

Returns a verdict + reason so the pipeline can log *why* a role was dropped
(observability). Exception companies (FAANG / global-AI) bypass comp/consultancy
filters per the user's rules.
"""
from __future__ import annotations

from dataclasses import dataclass

from rolescout.classify import is_exception_company
from rolescout.config import Config
from rolescout.models import CompanyTier, CompEstimate, JobPosting


@dataclass(frozen=True)
class FilterVerdict:
    keep: bool
    reason: str = ""


class JobFilter:
    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._blocklist = [b.lower() for b in cfg.exclusions.get("title_blocklist", [])]
        comp = cfg.compensation
        self._min_lpa = float(comp["min_acceptable_lpa"])
        self._preferred_lpa = float(comp["preferred_lpa"])

    def evaluate(
        self, job: JobPosting, tier: CompanyTier, comp: CompEstimate
    ) -> FilterVerdict:
        title = job.title.lower()

        # 1. role-type exclusion (applies to everyone)
        for bad in self._blocklist:
            if bad in title:
                return FilterVerdict(False, f"title matches blocklist term '{bad.strip()}'")

        if not job.title or not job.company:
            return FilterVerdict(False, "missing title/company")

        # 2. exception companies bypass the remaining (comp/consultancy) gates
        if is_exception_company(tier):
            return FilterVerdict(True, "exception company (FAANG/global-AI)")

        # 3. mass-hiring consultancy with below-preferred comp
        if tier == CompanyTier.CONSULTANCY and comp.lpa < self._preferred_lpa:
            return FilterVerdict(False, f"mass-consultancy below ₹{self._preferred_lpa} LPA")

        # 4. compensation floor
        if comp.lpa < self._min_lpa:
            return FilterVerdict(False, f"comp ₹{comp.lpa} LPA < floor ₹{self._min_lpa} LPA ({comp.basis})")

        return FilterVerdict(True, "passed")
