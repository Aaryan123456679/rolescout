import pytest

from rolescout.compensation import CompensationEstimator
from rolescout.models import CompanyTier, JobPosting, Seniority


@pytest.fixture
def est(cfg):
    return CompensationEstimator(cfg)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("₹35,00,000 - ₹50,00,000 a year", 42.5),
        ("30 - 42 LPA", 36.0),
        ("₹22,00,000 - ₹30,00,000 per year", 26.0),
        ("25 LPA", 25.0),
        ("₹2,00,000 a month", 24.0),     # monthly -> annual
        ("₹1.5 crore", 150.0),
    ],
)
def test_parse_inr(est, raw, expected):
    assert est.parse_salary(raw) == pytest.approx(expected, abs=0.6)


def test_parse_usd_range(est):
    # ($150k + $200k)/2 = 175k * 86 / 1e5 = 150.5 LPA
    lpa = est.parse_salary("$150,000 - $200,000")
    assert lpa == pytest.approx(150.5, abs=1.0)


def test_unparseable_returns_none(est):
    assert est.parse_salary("") is None
    assert est.parse_salary("Competitive") is None


def test_estimate_uses_band_when_missing(est):
    job = JobPosting(source="x", title="Backend Engineer", company="Unknown Co", salary_raw="")
    out = est.estimate(job, CompanyTier.UNKNOWN, Seniority.MID)
    assert not out.is_explicit
    assert out.lpa == pytest.approx(20.0)


def test_faang_band_higher(est):
    job = JobPosting(source="x", title="SWE", company="Google", salary_raw="")
    out = est.estimate(job, CompanyTier.FAANG, Seniority.SENIOR)
    assert out.lpa >= 80
