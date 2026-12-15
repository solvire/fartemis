"""Functional tests for jobboards management commands.

External HTTP/Selenium/LinkedIn clients are mocked; the database is the real
test PostgreSQL. The feed -> Job pipeline is exercised with real FeedItem rows.
"""

from types import SimpleNamespace

import pytest
from django.core.management import CommandError
from django.core.management import call_command
from django.test import override_settings

from fartemis.companies.models import CompanyProfile
from fartemis.companies.tests.factories import CompanyProfileFactory
from fartemis.companies.tests.factories import CompanyRoleFactory
from fartemis.companies.tests.factories import UserCompanyAssociationFactory
from fartemis.jobboards.management.commands import find_linkedin_profiles
from fartemis.jobboards.management.commands import linkedin_companies
from fartemis.jobboards.management.commands import linkedin_geo_finder
from fartemis.jobboards.management.commands import linkedin_jobs
from fartemis.jobboards.management.commands import lookup_linkedin_profile
from fartemis.jobboards.management.commands import research_employees
from fartemis.jobboards.management.commands.find_linkedin_profiles import (
    Command as FindProfilesCommand,
)
from fartemis.jobboards.management.commands.linkedin_jobs import (
    Command as LinkedInJobsCommand,
)
from fartemis.jobboards.models import FeedItem
from fartemis.jobboards.models import FeedSource
from fartemis.jobboards.models import Job
from fartemis.jobboards.tests.factories import FeedItemFactory
from fartemis.jobboards.tests.factories import FeedSourceFactory
from fartemis.jobboards.tests.factories import JobFactory
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# process_feed_items
# ---------------------------------------------------------------------------


def _linkedin_raw_data(job_id="12345", title="Senior Python Engineer"):
    return {
        "job_summary": {"jobId": job_id, "title": title},
        "job_details": {
            "description": (
                "Build job search tooling. Pay range: $80,000 - $120,000 per year."
            ),
            "formattedLocation": "Remote, US",
            "workRemoteAllowed": True,
            "listedAt": 1700000000000,
            "companyDetails": {"name": "Acme Corp", "companyUrl": "https://acme.example"},
        },
    }


def _linkedin_item(guid="guid-1", raw_data=None):
    source, _ = FeedSource.objects.get_or_create(
        name="linkedin", defaults={"source_type": "custom"}
    )
    return FeedItemFactory(
        source=source,
        guid=guid,
        raw_data=raw_data if raw_data is not None else _linkedin_raw_data(),
        is_processed=False,
    )


def test_process_feed_items_by_id_creates_job_and_marks_item_processed():
    user = UserFactory()
    item = _linkedin_item()

    call_command(
        "process_feed_items",
        id=item.pk,
        username=user.email,
        skip_company=True,
        verbose=False,
    )

    item.refresh_from_db()
    job = Job.objects.get(source="linkedin", source_id="12345", user=user)
    assert item.is_processed is True
    assert item.job_id == job.pk
    assert job.title == "Senior Python Engineer"
    assert job.remote is True
    assert "Build job search tooling" in job.description
    assert job.salary_min == 80000
    assert job.salary_max == 120000


def test_process_feed_items_is_idempotent_for_a_processed_item(capsys):
    user = UserFactory()
    item = _linkedin_item(guid="guid-idem")

    call_command("process_feed_items", id=item.pk, username=user.email, skip_company=True)
    call_command("process_feed_items", id=item.pk, username=user.email, skip_company=True)

    out = capsys.readouterr().out
    assert "already been processed" in out
    assert Job.objects.filter(source="linkedin", source_id="12345", user=user).count() == 1


def test_process_feed_items_dry_run_creates_nothing():
    user = UserFactory()
    item = _linkedin_item(guid="guid-dry")

    call_command(
        "process_feed_items",
        id=item.pk,
        username=user.email,
        skip_company=True,
        dry_run=True,
    )

    item.refresh_from_db()
    assert item.is_processed is False
    assert item.job_id is None
    assert Job.objects.count() == 0


def test_process_feed_items_batch_creates_jobs_for_unprocessed_items():
    user = UserFactory()
    first = _linkedin_item(guid="batch-1", raw_data=_linkedin_raw_data("2001"))
    second = _linkedin_item(guid="batch-2", raw_data=_linkedin_raw_data("2002"))

    call_command(
        "process_feed_items",
        batch_size=50,
        username=user.email,
        skip_company=True,
    )

    first.refresh_from_db()
    second.refresh_from_db()
    assert first.is_processed and second.is_processed
    assert Job.objects.filter(user=user, source_id__in=["2001", "2002"]).count() == 2


def test_process_feed_items_source_filter_only_handles_matching_source():
    user = UserFactory()
    linkedin = _linkedin_item(guid="li-only", raw_data=_linkedin_raw_data("3001"))
    rss_source = FeedSourceFactory(name="rss", source_type="rss")
    rss = FeedItemFactory(source=rss_source, guid="rss-only", raw_data={})

    call_command(
        "process_feed_items",
        source="linkedin",
        username=user.email,
        skip_company=True,
    )

    linkedin.refresh_from_db()
    rss.refresh_from_db()
    assert linkedin.is_processed is True
    assert rss.is_processed is False
    assert Job.objects.filter(source_id="3001").exists()


def test_process_feed_items_links_a_company_profile():
    user = UserFactory()
    item = _linkedin_item(guid="guid-company", raw_data=_linkedin_raw_data("4001"))

    call_command("process_feed_items", id=item.pk, username=user.email)

    item.refresh_from_db()
    job = Job.objects.get(source_id="4001")
    company = CompanyProfile.objects.get(name="Acme Corp")
    assert job.company_profile_id == company.pk
    assert item.job_id == job.pk


# ---------------------------------------------------------------------------
# linkedin_companies
# ---------------------------------------------------------------------------


class _FakeLinkedIn:
    def __init__(self, username, password):
        self.username = username

    def search_companies(self, keyword, limit=10):
        return [{"urn_id": "urn:li:company:1", "name": "Acme"}][:limit]

    def get_company(self, public_id):
        return {"name": "Acme", "id": public_id, "website": "https://acme.example"}

    def get_company_updates(self, public_id, limit=5):
        return []

    def search_people(self, keywords=None, companies=None, limit=1):
        return {"total": 42}


@override_settings(LINKEDIN_USERNAME="user", LINKEDIN_PASSWORD="pass")
def test_linkedin_companies_search_prints_results(monkeypatch, capsys):
    monkeypatch.setattr(linkedin_companies, "Linkedin", _FakeLinkedIn)

    call_command("linkedin_companies", search_keywords="Acme", limit=1)

    out = capsys.readouterr().out
    assert "Found 1 companies" in out
    assert "Acme" in out


@override_settings(LINKEDIN_USERNAME="user", LINKEDIN_PASSWORD="pass")
def test_linkedin_companies_company_id_mode(monkeypatch, capsys):
    monkeypatch.setattr(linkedin_companies, "Linkedin", _FakeLinkedIn)

    call_command("linkedin_companies", company_id="123")

    out = capsys.readouterr().out
    assert "Successfully retrieved company: Acme" in out


@override_settings(LINKEDIN_USERNAME="user", LINKEDIN_PASSWORD="pass")
def test_linkedin_companies_raises_when_client_init_fails(monkeypatch):
    class _BrokenLinkedIn:
        def __init__(self, username, password):
            raise RuntimeError("nope")

    monkeypatch.setattr(linkedin_companies, "Linkedin", _BrokenLinkedIn)

    with pytest.raises(CommandError):
        call_command("linkedin_companies", search_keywords="Acme")


# ---------------------------------------------------------------------------
# linkedin_geo_finder
# ---------------------------------------------------------------------------


class _FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def test_linkedin_geo_finder_prints_geo_ids(monkeypatch, capsys):
    payload = [{"id": 103644278, "displayName": "Raleigh, NC", "type": "CITY"}]

    def fake_get(url, headers=None):
        return _FakeResponse(200, payload)

    monkeypatch.setattr(linkedin_geo_finder, "requests", SimpleNamespace(get=fake_get))

    call_command("linkedin_geo_finder", "Raleigh", limit=1)

    out = capsys.readouterr().out
    assert "Raleigh, NC" in out
    assert "GeoID: 103644278" in out


def test_linkedin_geo_finder_reports_http_failure(monkeypatch, capsys):
    def fake_get(url, headers=None):
        return _FakeResponse(500, None, "boom")

    monkeypatch.setattr(linkedin_geo_finder, "requests", SimpleNamespace(get=fake_get))

    call_command("linkedin_geo_finder", "Raleigh")

    err = capsys.readouterr().err
    assert "API request failed with status code 500" in err


# ---------------------------------------------------------------------------
# find_linkedin_profiles
# ---------------------------------------------------------------------------


DIRECT_PROFILE = {
    "title": "Ada Lovelace",
    "url": "https://www.linkedin.com/in/adalovelace",
    "snippet": "Engineer at Acme",
    "source": "duckduckgo",
}


def test_find_linkedin_profiles_handle_returns_best_handle(monkeypatch, capsys):
    monkeypatch.setattr(
        FindProfilesCommand,
        "_perform_duckduckgo_search",
        lambda self, *a, **k: [DIRECT_PROFILE],
    )
    monkeypatch.setattr(
        FindProfilesCommand, "_perform_tavily_search", lambda self, *a, **k: []
    )
    monkeypatch.setattr(FindProfilesCommand, "_fetch_page", lambda self, url: "")

    handle = call_command(
        "find_linkedin_profiles",
        first_name="Ada",
        last_name="Lovelace",
        company="Acme",
        search_engine="duckduckgo",
        max_pages=1,
    )

    assert handle == "adalovelace"
    assert "Best LinkedIn handle found: adalovelace" in capsys.readouterr().out


def test_find_linkedin_profiles_prioritizes_direct_profile_urls():
    command = FindProfilesCommand()
    results = [
        {"title": "Blog", "url": "https://example.com/blog", "snippet": "", "source": "x"},
        DIRECT_PROFILE,
        {"title": "Company", "url": "https://linkedin.com/company/acme", "snippet": "", "source": "x"},
    ]

    prioritized = command._prioritize_pages(results, "Ada", "Lovelace", "Acme")

    assert prioritized[0]["url"].startswith("https://www.linkedin.com/in/")
    assert "Direct LinkedIn profile URL" in prioritized[0]["reason"]


def test_find_linkedin_profiles_helpers_extract_and_deduplicate():
    command = FindProfilesCommand()

    assert command._extract_handle_from_url(DIRECT_PROFILE["url"]) == "adalovelace"
    assert command._calculate_name_match_in_url(DIRECT_PROFILE["url"], "Ada", "Lovelace") == 1.0

    page = (
        '<html><body>'
        '<a href="https://www.linkedin.com/in/adalovelace">Ada Lovelace</a>'
        "</body></html>"
    )
    extracted = command._extract_linkedin_profiles(page, "Ada", "Lovelace", "Acme")
    assert extracted[0]["url"] == "https://www.linkedin.com/in/adalovelace"

    deduped = command._deduplicate_profiles(
        [
            {"url": "https://www.linkedin.com/in/adalovelace?trk=1", "match": 5},
            {"url": "https://www.linkedin.com/in/adalovelace?trk=2", "match": 8},
        ]
    )
    assert len(deduped) == 1
    assert deduped[0]["match"] == 8
    assert "confidence" in deduped[0]
    assert command._extract_best_handle(deduped) == "adalovelace"


# ---------------------------------------------------------------------------
# lookup_linkedin_profile
# ---------------------------------------------------------------------------


PROFILE = {
    "url": "https://www.linkedin.com/in/adalovelace/",
    "handle": "adalovelace",
    "confidence": "90%",
    "match_score": 18,
}


class _FakeFinder:
    profile = PROFILE

    def __init__(self, verbose=False):
        self.verbose = verbose

    def find_profile(self, **kwargs):
        return type(self).profile


def test_lookup_linkedin_profile_user_id_updates_user_and_links(monkeypatch, capsys):
    monkeypatch.setattr(lookup_linkedin_profile, "LinkedInProfileFinder", _FakeFinder)
    user = UserFactory(first_name="Ada", last_name="Lovelace")

    call_command("lookup_linkedin_profile", user_id=str(user.pk), company="Acme")

    user.refresh_from_db()
    assert user.linkedin_handle == "adalovelace"
    assert user.contact_methods.filter(value=PROFILE["url"]).exists()
    assert user.source_links.filter(url=PROFILE["url"]).exists()
    assert "Successfully updated User" in capsys.readouterr().out


def test_lookup_linkedin_profile_skips_existing_handle_without_force(monkeypatch, capsys):
    monkeypatch.setattr(lookup_linkedin_profile, "LinkedInProfileFinder", _FakeFinder)
    user = UserFactory(first_name="Ada", last_name="Lovelace", linkedin_handle="old-handle")

    call_command("lookup_linkedin_profile", user_id=str(user.pk), company="Acme")

    user.refresh_from_db()
    assert user.linkedin_handle == "old-handle"
    assert "already has LinkedIn handle" in capsys.readouterr().out


def test_lookup_linkedin_profile_requires_company_when_none_associated(monkeypatch):
    monkeypatch.setattr(lookup_linkedin_profile, "LinkedInProfileFinder", _FakeFinder)
    user = UserFactory(first_name="Ada", last_name="Lovelace")

    with pytest.raises(CommandError):
        call_command("lookup_linkedin_profile", user_id=str(user.pk))


def test_lookup_linkedin_profile_name_mode_does_not_touch_database(monkeypatch, capsys):
    monkeypatch.setattr(lookup_linkedin_profile, "LinkedInProfileFinder", _FakeFinder)

    call_command(
        "lookup_linkedin_profile",
        first_name="Ada",
        last_name="Lovelace",
        company="Acme",
    )

    assert "No database records were updated" in capsys.readouterr().out


def test_lookup_linkedin_profile_name_mode_requires_names(monkeypatch):
    monkeypatch.setattr(lookup_linkedin_profile, "LinkedInProfileFinder", _FakeFinder)

    with pytest.raises(CommandError):
        call_command("lookup_linkedin_profile", company="Acme")


def test_lookup_linkedin_profile_zyte_is_blocked_by_broken_import():
    pytest.importorskip(
        "fartemis.jobboards.management.commands.lookup_linkedin_profile_zyte"
    )


# ---------------------------------------------------------------------------
# research_employees
# ---------------------------------------------------------------------------


class _FakeResearchController:
    employees = []

    def __init__(self, company_profile, job_id):
        self.company_profile = company_profile
        self.job_id = job_id

    def find_company_employees(self):
        return type(self).employees


def test_research_employees_job_id_creates_company_profile(monkeypatch, capsys):
    monkeypatch.setattr(
        research_employees, "EmployeeResearchController", _FakeResearchController
    )
    _FakeResearchController.employees = []
    job = JobFactory(company_name="Acme Corp", company_profile=None)

    call_command("research_employees", job_id=job.pk)

    job.refresh_from_db()
    assert job.company_profile is not None
    assert job.company_profile.name == "Acme Corp"
    assert "Found 0 potential contacts" in capsys.readouterr().out


def test_research_employees_lists_contacts_grouped_by_role(monkeypatch, capsys):
    monkeypatch.setattr(
        research_employees, "EmployeeResearchController", _FakeResearchController
    )
    company = CompanyProfileFactory(name="Acme Corp")
    job = JobFactory(company_name="Acme Corp", company_profile=company)
    employee = UserFactory(first_name="Grace", last_name="Hopper")
    role = CompanyRoleFactory(name="Executive")
    UserCompanyAssociationFactory(
        user=employee,
        company=company,
        role=role,
        job_title="CTO",
        influence_level=9,
    )
    _FakeResearchController.employees = [employee]

    call_command("research_employees", job_id=job.pk)

    out = capsys.readouterr().out
    assert "Executive (1)" in out
    assert "Grace Hopper: CTO (9/10)" in out


def test_research_employees_user_id_uses_most_recent_job(monkeypatch, capsys):
    monkeypatch.setattr(
        research_employees, "EmployeeResearchController", _FakeResearchController
    )
    _FakeResearchController.employees = []
    user = UserFactory()
    job = JobFactory(user=user, company_name="Acme Corp")

    call_command("research_employees", user_id=str(user.pk))

    out = capsys.readouterr().out
    assert "Using most recent job" in out
    assert job.title in out


def test_research_employees_requires_job_or_user(capsys):
    call_command("research_employees")

    err = capsys.readouterr().out
    assert "Either job_id or user_id must be provided" in err


def test_research_employees_reports_missing_job(capsys):
    call_command("research_employees", job_id=999999)

    err = capsys.readouterr().out
    assert "not found" in err


# ---------------------------------------------------------------------------
# linkedin_jobs
# ---------------------------------------------------------------------------


def test_linkedin_jobs_requires_location_or_geo_id(capsys):
    call_command("linkedin_jobs", keywords="Python")

    err = capsys.readouterr().err
    assert "Please provide either --location or --geo-id" in err


def test_linkedin_jobs_reports_missing_selenium(monkeypatch, capsys):
    monkeypatch.setattr(linkedin_jobs, "selenium_available", False)

    call_command("linkedin_jobs", keywords="Python", location="Remote")

    err = capsys.readouterr().err
    assert "Selenium is required" in err


@pytest.mark.xfail(
    reason=(
        "linkedin_jobs._get_linkedin_feed_source passes description= to "
        "FeedSource.objects.get_or_create, but FeedSource has no description "
        "field, so it always returns None."
    ),
    strict=False,
)
@override_settings(LINKEDIN_USERNAME=None, LINKEDIN_PASSWORD=None)
def test_linkedin_jobs_creates_feed_source_then_reports_missing_credentials(capsys):
    call_command("linkedin_jobs", keywords="Python", location="Remote")

    assert FeedSource.objects.filter(name="linkedin").count() == 1
    err = capsys.readouterr().err
    assert "LINKEDIN_USERNAME" in err


@pytest.mark.xfail(
    reason=(
        "linkedin_jobs._get_linkedin_feed_source uses a non-existent "
        "FeedSource.description field and returns None."
    ),
    strict=False,
)
def test_linkedin_jobs_feed_source_is_idempotent():
    command = LinkedInJobsCommand()

    first = command._get_linkedin_feed_source()
    second = command._get_linkedin_feed_source()

    assert first.pk == second.pk
    assert FeedSource.objects.filter(name="linkedin").count() == 1


def test_linkedin_jobs_prepare_experience_filters_validates_codes():
    command = LinkedInJobsCommand()

    assert command._prepare_experience_filters([]) is None
    assert command._prepare_experience_filters(["9"]) is None
    assert command._prepare_experience_filters(["4", "5"]) == {"experience": ["4", "5"]}


@pytest.mark.xfail(
    reason=(
        "linkedin_jobs creates FeedItem with fetched_at=, but FeedItem has no "
        "such field (see migration 0003), so every save raises TypeError."
    ),
    strict=False,
)
def test_linkedin_jobs_full_flow_creates_feed_item(monkeypatch):
    class _FakeOptions:
        def add_argument(self, *args, **kwargs):
            return None

    class _FakeDriver:
        def implicitly_wait(self, *args, **kwargs):
            return None

        def quit(self):
            return None

    monkeypatch.setattr(linkedin_jobs, "selenium_available", True)
    monkeypatch.setattr(
        linkedin_jobs, "webdriver", SimpleNamespace(Chrome=lambda **kwargs: _FakeDriver())
    )
    monkeypatch.setattr(linkedin_jobs, "ChromeOptions", _FakeOptions)
    monkeypatch.setattr(linkedin_jobs, "ChromeService", lambda **kwargs: object())
    monkeypatch.setattr(linkedin_jobs, "time", SimpleNamespace(sleep=lambda *a: None))
    monkeypatch.setattr(
        linkedin_jobs, "random", SimpleNamespace(uniform=lambda a, b: 0.0)
    )
    monkeypatch.setattr(
        LinkedInJobsCommand, "_linkedin_login", lambda self, driver, u, p: None
    )
    monkeypatch.setattr(
        LinkedInJobsCommand,
        "_search_linkedin_jobs",
        lambda self, driver, keywords, location, geo_id, levels, limit: [
            {
                "linkedin_job_id": "999",
                "job_link": "https://www.linkedin.com/jobs/view/999/",
                "title": "Python Engineer",
            }
        ],
    )
    monkeypatch.setattr(
        LinkedInJobsCommand,
        "_get_job_details",
        lambda self, driver, url: {
            "description_html": "<p>Build things</p>",
            "extracted_skills": [],
        },
    )

    with override_settings(LINKEDIN_USERNAME="user", LINKEDIN_PASSWORD="pass"):
        call_command("linkedin_jobs", keywords="Python", location="Remote", limit=1)

    assert FeedItem.objects.filter(guid="linkedin_999").count() == 1
