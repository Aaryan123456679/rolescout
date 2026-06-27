"""Compensation estimation.

Canonical unit everywhere downstream: INR lakhs per annum (LPA).

Two paths:
  1. Explicit  — parse the posting's salary string (multi-currency, ranges,
     per-month / per-hour, Indian & Western number grouping).
  2. Estimated — when absent, look up an (company-tier x seniority) band.
FAANG / global-AI are never penalized for a missing salary (exception list).
"""
from __future__ import annotations

import re

from rolescout.config import Config
from rolescout.models import CompanyTier, CompEstimate, JobPosting, Seniority

_NUM = re.compile(r"(\d[\d,]*\.?\d*)\s*(lpa|lakhs?|lacs?|crores?|cr|k|mn|m)?", re.I)

_CURRENCY_HINTS = [
    ("INR", ("₹", "inr", "rs.", "rs ", "lpa", "lakh", "lac", "crore")),
    ("USD", ("$", "usd")),
    ("GBP", ("£", "gbp")),
    ("EUR", ("€", "eur")),
    ("SGD", ("sgd", "s$")),
    ("JPY", ("¥", "jpy", "yen")),
]

_SUFFIX_MULT = {
    "lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
    "crore": 1e7, "crores": 1e7, "cr": 1e7,
    "k": 1e3, "m": 1e6, "mn": 1e6,
}

_SANE_MIN_LPA = 1.0
_SANE_MAX_LPA = 2000.0      # 20 crore guardrail


class CompensationEstimator:
    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        comp = cfg.compensation
        self._fx: dict[str, float] = comp["fx_rates"]
        self._bands: dict[str, dict[str, float]] = comp["estimation_bands"]

    # ---- public API --------------------------------------------------------
    def estimate(self, job: JobPosting, tier: CompanyTier, seniority: Seniority) -> CompEstimate:
        explicit = self.parse_salary(job.salary_raw)
        if explicit is not None:
            return CompEstimate(lpa=explicit, is_explicit=True, basis=f"parsed: {job.salary_raw.strip()[:60]}")
        band = self._bands.get(tier.value, self._bands["unknown"])
        lpa = float(band.get(seniority.value, band.get("mid", 20)))
        return CompEstimate(
            lpa=lpa, is_explicit=False,
            basis=f"estimated: {tier.value}/{seniority.value} band",
        )

    # ---- salary parsing ----------------------------------------------------
    def parse_salary(self, raw: str) -> float | None:
        if not raw or not raw.strip():
            return None
        text = raw.lower()
        currency = self._detect_currency(text)
        period_factor = self._detect_period(text)
        default_unit = self._default_unit(text)

        values: list[float] = []
        for num_str, suffix in _NUM.findall(text):
            try:
                base = float(num_str.replace(",", ""))
            except ValueError:
                continue
            if base == 0:
                continue
            mult = _SUFFIX_MULT.get(suffix.lower()) if suffix else default_unit
            values.append(base * mult)
        if not values:
            return None

        annual_src = (min(values) + max(values)) / 2.0 * period_factor   # midpoint of range
        annual_inr = annual_src * self._fx.get(currency, 1.0)
        lpa = round(annual_inr / 1e5, 2)
        if lpa < _SANE_MIN_LPA or lpa > _SANE_MAX_LPA:
            return None
        return lpa

    # ---- helpers -----------------------------------------------------------
    @staticmethod
    def _detect_currency(text: str) -> str:
        for code, hints in _CURRENCY_HINTS:
            if any(h in text for h in hints):
                return code
        return "INR"

    @staticmethod
    def _detect_period(text: str) -> float:
        if any(t in text for t in ("/mo", "per month", "a month", "monthly", " pm")):
            return 12.0
        if any(t in text for t in ("/hr", "per hour", "hourly", "an hour")):
            return 2080.0
        if any(t in text for t in ("/wk", "per week", "weekly")):
            return 52.0
        return 1.0

    @staticmethod
    def _default_unit(text: str) -> float:
        """Suffix-less numbers in 'lpa'/'lakh'/'crore' contexts get the right scale."""
        if "crore" in text or re.search(r"\bcr\b", text):
            return 1e7
        if "lpa" in text or "lakh" in text or "lac" in text:
            return 1e5
        return 1.0
