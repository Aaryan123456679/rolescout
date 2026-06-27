"""Classification helpers: company tier, seniority, location key.

Pure functions over Config — no I/O, trivially unit-testable.
"""
from __future__ import annotations

import re

from rolescout.config import Config
from rolescout.models import CompanyTier, Seniority

_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|architect|sde\s*[3-4]|l[4-7])\b", re.I)
_JUNIOR = re.compile(r"\b(junior|jr\.?|intern|fresher|graduate|entry[\s-]?level|sde\s*1|associate)\b", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).strip()


def classify_company(company: str, cfg: Config) -> CompanyTier:
    """Match company against the configured lists (substring, case-insensitive)."""
    c = _norm(company)
    if not c:
        return CompanyTier.UNKNOWN
    groups = cfg.companies
    for needle in groups.get("faang", []):
        if needle in c:
            return CompanyTier.FAANG
    for needle in groups.get("global_ai", []):
        if needle in c:
            return CompanyTier.GLOBAL_AI
    for needle in groups.get("consultancy_blocklist", []):
        if needle in c:
            return CompanyTier.CONSULTANCY
    for needle in groups.get("tier1_product", []):
        if needle in c:
            return CompanyTier.TIER1_PRODUCT
    return CompanyTier.UNKNOWN


def is_exception_company(tier: CompanyTier) -> bool:
    """FAANG / global-AI: never excluded for missing/low comp."""
    return tier in (CompanyTier.FAANG, CompanyTier.GLOBAL_AI)


def infer_seniority(title: str, description: str = "") -> Seniority:
    text = f"{title} {description[:400]}"
    if _SENIOR.search(text):
        return Seniority.SENIOR
    if _JUNIOR.search(text):
        return Seniority.JUNIOR
    return Seniority.MID


# Ordered longest-key-first so "remote-india" matches before "remote".
def resolve_location_key(location: str, is_remote: bool, cfg: Config) -> str:
    loc = _norm(location)
    scores = cfg.location_scores
    if is_remote or "remote" in loc:
        if "india" in loc or not loc or loc == "remote":
            if "remote-india" in scores:
                return "remote-india"
        return "remote-worldwide" if "remote-worldwide" in scores else "remote-india"
    keys = sorted((k for k in scores if not k.startswith("_")), key=len, reverse=True)
    for key in keys:
        if key.replace("-", " ") in loc:
            return key
    return "_default"
