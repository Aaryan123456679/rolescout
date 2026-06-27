from rolescout.classify import classify_company
from rolescout.compensation import CompensationEstimator
from rolescout.filters import JobFilter
from rolescout.models import CompanyTier, CompEstimate, JobPosting


def _job(**kw) -> JobPosting:
    base = dict(source="x", title="Backend Engineer", company="Acme", salary_raw="")
    base.update(kw)
    return JobPosting(**base)


def test_blocklist_title_dropped(cfg):
    f = JobFilter(cfg)
    job = _job(title="QA Automation Engineer", company="Acme")
    comp = CompEstimate(lpa=30, is_explicit=True, basis="t")
    assert not f.evaluate(job, CompanyTier.UNKNOWN, comp).keep


def test_comp_floor_drops_low(cfg):
    f = JobFilter(cfg)
    job = _job(company="Tiny Co")
    comp = CompEstimate(lpa=12, is_explicit=True, basis="t")
    assert not f.evaluate(job, CompanyTier.UNKNOWN, comp).keep


def test_faang_bypasses_comp_floor(cfg):
    f = JobFilter(cfg)
    job = _job(company="Google")
    tier = classify_company("Google", cfg)
    comp = CompEstimate(lpa=0, is_explicit=False, basis="t")
    assert f.evaluate(job, tier, comp).keep


def test_consultancy_below_preferred_dropped(cfg):
    f = JobFilter(cfg)
    job = _job(company="Infosys")
    tier = classify_company("Infosys", cfg)
    assert tier == CompanyTier.CONSULTANCY
    comp = CompEstimate(lpa=22, is_explicit=True, basis="t")  # >floor but <preferred
    assert not f.evaluate(job, tier, comp).keep


def test_good_role_kept(cfg):
    f = JobFilter(cfg)
    job = _job(company="Razorpay", title="Senior Backend Engineer")
    tier = classify_company("Razorpay", cfg)
    comp = CompEstimate(lpa=40, is_explicit=True, basis="t")
    assert f.evaluate(job, tier, comp).keep
