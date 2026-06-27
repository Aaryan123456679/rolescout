from rolescout.compensation import CompensationEstimator
from rolescout.models import JobPosting
from rolescout.scoring.engine import ScoringEngine


def _engine(cfg):
    return ScoringEngine(cfg, CompensationEstimator(cfg))


def test_strong_backend_role_scores_high(cfg):
    eng = _engine(cfg)
    job = JobPosting(
        source="x", title="Senior Backend Engineer", company="Razorpay",
        location="Bangalore, India",
        description="distributed systems, golang, kafka, postgresql, redis, "
                    "concurrency, system design, microservices, high throughput",
        salary_raw="₹35,00,000 - ₹50,00,000",
    )
    sj = eng.score(job)
    assert sj.breakdown.technical_match >= 0.8
    assert sj.breakdown.location_preference == 1.0
    assert sj.final_score >= 0.7


def test_subscores_in_unit_range(cfg):
    eng = _engine(cfg)
    job = JobPosting(source="x", title="AI Engineer", company="Meesho",
                     location="Hyderabad, India",
                     description="rag llm embeddings inference", salary_raw="30 LPA")
    sj = eng.score(job)
    b = sj.breakdown
    for v in (b.technical_match, b.career_growth, b.compensation_potential,
              b.location_preference, b.company_quality, b.interview_probability,
              b.competition):
        assert 0.0 <= v <= 1.0
    assert 0.0 <= sj.final_score <= 1.0


def test_weights_sum_validation(cfg):
    # engine construction must succeed (weights sum to 1.0 in config)
    assert _engine(cfg) is not None


def test_mba_bonus_applied(cfg):
    eng = _engine(cfg)
    job = JobPosting(source="x", title="Founding Engineer", company="Startup",
                     location="Remote, India",
                     description="0 to 1 product strategy cross-functional stakeholder",
                     salary_raw="30 LPA")
    sj = eng.score(job)
    assert sj.breakdown.mba_bonus > 0
