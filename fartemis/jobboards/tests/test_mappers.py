"""Functional tests for the jobboards mappers.

Covers the salary extraction helpers, the LinkedIn mapper (raw dict -> Job
field mapping and de-duplication), and the base mapper helpers (skills,
keywords, HTML, employment type).

No external HTTP is touched: salary tests use descriptions with a
high-confidence pattern match so the LLM branch is never reached, and the one
test that exercises the LLM fallback monkeypatches the LLM helper.
"""

import pytest

from fartemis.jobboards.constants import EmploymentType
from fartemis.jobboards.constants import JobSource
from fartemis.jobboards.mappers import LinkedInJobMapper
from fartemis.jobboards.mappers import _convert_k_notation
from fartemis.jobboards.mappers import _extract_salary_with_patterns
from fartemis.jobboards.mappers import extract_salary_info
from fartemis.jobboards.models import Job
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Salary extraction helpers (pure functions, no DB, no LLM for the patterns)
# ---------------------------------------------------------------------------


def test_convert_k_notation():
    assert _convert_k_notation("80k") == 80000.0
    assert _convert_k_notation("120,000") == 120000.0
    assert _convert_k_notation("80") == 80.0
    assert _convert_k_notation("$90k") == 90000.0
    assert _convert_k_notation("") is None


def test_extract_salary_pattern_range():
    result = _extract_salary_with_patterns(
        "Compensation: $80,000 - $120,000 per year."
    )
    assert result["has_salary"] is True
    assert result["salary_min"] == 80000.0
    assert result["salary_max"] == 120000.0
    assert result["salary_currency"] == "USD"
    assert result["salary_period"] == "yearly"
    assert result["confidence"] == 0.9


def test_extract_salary_pattern_range_k_notation():
    result = _extract_salary_with_patterns("Pay range $90k - $110k")
    assert result["has_salary"] is True
    assert result["salary_min"] == 90000.0
    assert result["salary_max"] == 110000.0


def test_extract_salary_pattern_single_value():
    result = _extract_salary_with_patterns("We pay up to $150,000 annually")
    assert result["has_salary"] is True
    assert result["salary_min"] is None
    assert result["salary_max"] == 150000.0
    assert result["salary_period"] == "yearly"
    assert result["confidence"] == 0.7


def test_extract_salary_pattern_no_match():
    result = _extract_salary_with_patterns("No salary information here.")
    assert result["has_salary"] is False
    assert result["salary_min"] is None
    assert result["salary_max"] is None
    assert result["confidence"] == 0.0


def test_extract_salary_info_empty_description():
    result = extract_salary_info("")
    assert result["has_salary"] is False
    assert result["salary_min"] is None
    assert result["salary_currency"] == "USD"


def test_extract_salary_info_high_confidence_skips_llm(monkeypatch):
    calls = {"llm": 0}

    def _llm_stub(description, user=None):
        calls["llm"] += 1
        return {"has_salary": False}

    monkeypatch.setattr(
        "fartemis.jobboards.mappers._extract_salary_with_llm", _llm_stub
    )
    result = extract_salary_info("Salary range: $100,000 - $140,000 per year")
    assert calls["llm"] == 0
    assert result["salary_min"] == 100000.0
    assert result["salary_max"] == 140000.0


def test_extract_salary_info_falls_back_to_llm(monkeypatch):
    llm_result = {
        "has_salary": True,
        "salary_min": 50000.0,
        "salary_max": 70000.0,
        "salary_currency": "EUR",
        "salary_period": "yearly",
        "confidence": 0.85,
        "raw_match": "competitive",
    }
    monkeypatch.setattr(
        "fartemis.jobboards.mappers._extract_salary_with_llm",
        lambda description, user=None: llm_result,
    )
    result = extract_salary_info("Competitive salary based on experience.")
    assert result is llm_result


# ---------------------------------------------------------------------------
# Base mapper helpers
# ---------------------------------------------------------------------------


def test_extract_html_content_escapes_and_breaks_lines():
    mapper = LinkedInJobMapper()
    html = mapper.extract_html_content("a < b & c\nnext")
    assert html == "<div>a &lt; b &amp; c<br>next</div>"


def test_extract_html_content_empty():
    mapper = LinkedInJobMapper()
    assert mapper.extract_html_content("") == ""


def test_extract_keywords_includes_title_and_skills():
    mapper = LinkedInJobMapper()
    keywords = mapper.extract_keywords(
        "Senior Python Engineer", "We need Python and Django skills."
    )
    assert "senior" in keywords
    assert "engineer" in keywords
    assert "python" in keywords
    assert "django" in keywords


def test_mapper_extract_salary_info_delegates_to_patterns():
    mapper = LinkedInJobMapper()
    result = mapper.extract_salary_info("Salary: $50,000 - $60,000")
    assert result["salary_min"] == 50000.0
    assert result["salary_max"] == 60000.0


def test_find_existing_job_filters_by_user():
    user = UserFactory()
    other = UserFactory()
    Job.objects.create(
        title="Backend Engineer",
        company_name="Acme",
        description="desc",
        url="https://example.com/job",
        source=JobSource.LINKEDIN,
        source_id="555",
        user=user,
    )
    mapper = LinkedInJobMapper()
    assert mapper.find_existing_job(JobSource.LINKEDIN, "555", user) is not None
    assert mapper.find_existing_job(JobSource.LINKEDIN, "555", other) is None


# ---------------------------------------------------------------------------
# LinkedInJobMapper
# ---------------------------------------------------------------------------


def _linkedin_details():
    return {
        "description": {
            "text": "We need Python and Django. Pay range $90,000 - $120,000 per year."
        },
        "formattedLocation": "Remote, US",
        "workRemoteAllowed": True,
        "listedAt": 1700000000000,
        "companyDetails": {
            "com.linkedin.voyager.deco.jobs.web.shared.WebCompactJobPostingCompany": {
                "companyResolutionResult": {"name": "Acme Corp"}
            }
        },
        "applyMethod": {
            "com.linkedin.voyager.jobs.OffsiteApply": {
                "companyApplyUrl": "https://acme.example/apply"
            }
        },
    }


def test_linkedin_mapper_creates_job_from_raw_dicts():
    user = UserFactory()
    summary = {"title": "Backend Engineer", "jobId": "12345"}

    job = LinkedInJobMapper().map_job(summary, _linkedin_details(), user=user)

    assert job is not None
    assert job.pk is not None
    assert job.source == JobSource.LINKEDIN
    assert job.source_id == "12345"
    assert job.title == "Backend Engineer"
    assert job.company_name == "Acme Corp"
    assert job.location == "Remote, US"
    assert job.remote is True
    assert job.url == "https://acme.example/apply"
    assert job.user == user
    assert "Python" in job.required_skills
    assert "Django" in job.required_skills
    assert job.salary_min == 90000
    assert job.salary_max == 120000
    assert job.salary_currency == "USD"


def test_linkedin_mapper_dedupes_by_source_and_user():
    user = UserFactory()
    summary = {"title": "Data Scientist", "jobId": "999"}
    details = {"description": {"text": "Pay $90,000 - $110,000."}}

    mapper = LinkedInJobMapper()
    first = mapper.map_job(summary, details, user=user)
    second = mapper.map_job(summary, details, user=user)

    assert first.pk == second.pk
    assert (
        Job.objects.filter(
            source=JobSource.LINKEDIN, source_id="999", user=user
        ).count()
        == 1
    )


def test_linkedin_mapper_returns_none_without_job_id():
    assert LinkedInJobMapper().map_job({}, None) is None


def test_linkedin_mapper_extracts_id_from_entity_urn():
    user = UserFactory()
    summary = {"title": "Product Manager", "entityUrn": "urn:li:fsd_jobPosting:777"}
    details = {"description": {"text": "Pay $100,000 - $150,000."}}

    job = LinkedInJobMapper().map_job(summary, details, user=user)

    assert job is not None
    assert job.source_id == "777"
    assert job.user == user


def test_linkedin_extract_skills_from_description():
    skills = LinkedInJobMapper().extract_skills(
        {"title": "Engineer"},
        {"description": {"text": "We use Python, Django and AWS."}},
    )
    assert "Python" in skills
    assert "Django" in skills
    assert "AWS" in skills


def test_linkedin_extract_employment_type():
    mapper = LinkedInJobMapper()
    assert mapper.extract_employment_type("This is a part-time role") == EmploymentType.PART_TIME
    assert mapper.extract_employment_type("Contract position") == EmploymentType.CONTRACT
    assert mapper.extract_employment_type("Summer internship") == EmploymentType.INTERNSHIP
    assert mapper.extract_employment_type("A normal role") == EmploymentType.FULL_TIME
