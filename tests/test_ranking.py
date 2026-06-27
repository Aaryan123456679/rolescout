from rolescout.models import (
    CompanyTier, CompEstimate, JobPosting, ScoreBreakdown, ScoredJob, Seniority,
)
from rolescout.ranking import Ranker


def _scored(score, loc_key, tier=CompanyTier.TIER1_PRODUCT, lpa=30.0,
            explicit=True, company="Co") -> ScoredJob:
    return ScoredJob(
        posting=JobPosting(source="x", title="Backend Engineer", company=company,
                           location=loc_key),
        tier=tier, seniority=Seniority.MID,
        comp=CompEstimate(lpa=lpa, is_explicit=explicit, basis="t"),
        location_key=loc_key,
        breakdown=ScoreBreakdown(company_quality=0.8),
        final_score=score,
    )


def test_higher_score_ranks_first(cfg):
    r = Ranker(cfg)
    jobs = [_scored(0.60, "bangalore"), _scored(0.90, "pune")]
    ranked = r.rank(jobs)
    assert ranked[0].final_score == 0.90
    assert ranked[0].rank == 1


def test_same_band_bangalore_beats_hyderabad(cfg):
    r = Ranker(cfg)
    jobs = [_scored(0.801, "hyderabad"), _scored(0.802, "bangalore")]
    ranked = r.rank(jobs)
    # both round to band 0.80 -> location tie-break: Bangalore wins
    assert ranked[0].location_key == "bangalore"


def test_remote_india_beats_other_indian_city(cfg):
    r = Ranker(cfg)
    jobs = [_scored(0.80, "pune"), _scored(0.80, "remote-india")]
    ranked = r.rank(jobs)
    assert ranked[0].location_key == "remote-india"


def test_faang_prestige_beats_higher_comp_in_band(cfg):
    r = Ranker(cfg)
    same_loc = "bangalore"
    faang = _scored(0.80, same_loc, tier=CompanyTier.FAANG, lpa=40, company="Google")
    rich = _scored(0.80, same_loc, tier=CompanyTier.TIER1_PRODUCT, lpa=60, company="Co")
    ranked = r.rank([rich, faang])
    assert ranked[0].tier == CompanyTier.FAANG


def test_higher_comp_beats_prestige_for_non_faang(cfg):
    r = Ranker(cfg)
    same_loc = "bangalore"
    a = _scored(0.80, same_loc, tier=CompanyTier.TIER1_PRODUCT, lpa=50)
    b = _scored(0.80, same_loc, tier=CompanyTier.FUNDED_STARTUP, lpa=35)
    ranked = r.rank([b, a])
    assert ranked[0].comp.lpa == 50


def test_limit_applied(cfg):
    r = Ranker(cfg)
    jobs = [_scored(0.5 + i / 100, "bangalore") for i in range(50)]
    assert len(r.rank(jobs, limit=40)) == 40
