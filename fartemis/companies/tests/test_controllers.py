"""Functional tests for the companies controllers.

These exercise the public transformation surface of
``fartemis.companies.controllers``: the company research pipeline (input ->
DB state), the LinkedIn profile finder helpers, and the employee research
controller. External HTTP/LLM transports are mocked; the logic under test and
the database are real.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from fartemis.companies import controllers
from fartemis.companies.models import CompanyResearchLog
from fartemis.companies.models import CompanyResearchReferences
from fartemis.companies.models import CompanyProfile
from fartemis.companies.models import CompanyRole
from fartemis.companies.tests.factories import CompanyProfileFactory
from fartemis.users.models import ContactMethodType
from fartemis.users.models import User
from fartemis.users.models import UserCompanyAssociation
from fartemis.users.models import UserContactMethod
from fartemis.users.models import UserSourceLink

pytestmark = pytest.mark.django_db


@contextmanager
def _fake_trace(*args, **kwargs):
    """Stand-in for ``langsmith.trace`` that never touches the network."""
    run = MagicMock()
    yield run


@pytest.fixture(autouse=True)
def _no_langsmith(monkeypatch):
    monkeypatch.setattr(controllers.langsmith, "trace", _fake_trace)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block the ``requests`` transport used by the controller helpers."""
    session = MagicMock()
    session.headers = {}
    session.get.return_value = MagicMock(status_code=404, text="")
    monkeypatch.setattr(controllers.requests, "Session", MagicMock(return_value=session))
    return session


@pytest.fixture
def make_controller(monkeypatch):
    """Build a ``CompanyResearchController`` with the React agent stubbed out.

    The real ``create_react_agent`` wiring needs a prompt argument and an LLM,
    so it is replaced with a mock agent the tests configure directly.
    """

    def _factory(llm=None, tavily=None, agent=None):
        agent = agent if agent is not None else MagicMock()
        monkeypatch.setattr(controllers, "create_react_agent", lambda *a, **k: agent)
        return controllers.CompanyResearchController(
            llm=llm if llm is not None else MagicMock(),
            tavily_search=tavily if tavily is not None else MagicMock(),
            langsmith_client=MagicMock(),
        )

    return _factory


def _agent_returning(analysis, references):
    action = MagicMock()
    action.tool = "tavily_search_tool"
    action.tool_input = {"query": "acme"}
    agent = MagicMock()
    message = MagicMock()
    message.content = analysis
    agent.invoke.return_value = {
        "messages": [message],
        "intermediate_steps": [[action, json.dumps(references)]],
    }
    return agent


# ---------------------------------------------------------------------------
# CompanyResearchController.research_company (input -> DB state)
# ---------------------------------------------------------------------------


def test_research_company_persists_analysis_and_profile(make_controller):
    company = CompanyProfileFactory(
        name="Acme Corporation",
        website="https://acme.com",
        careers_page_url="https://acme.com/careers/jobs",
        headquarters_city="Raleigh",
        headquarters_state="NC",
        headquarters_country="United States",
    )
    analysis = "Acme Corporation is a growing software company based in the United States."
    extraction = {
        "description": "A software company.",
        "founded_year": 2001,
        "employee_count_min": 51,
        "employee_count_max": 200,
        "headquarters_city": "Raleigh",
        "headquarters_state": "NC",
        "headquarters_country": "United States",
        "is_public": True,
        "stock_symbol": "ACME",
        "funding_status": "b",
        "glassdoor_rating": 4.1,
        "indeed_rating": 3.9,
        "employee_sentiment_score": 4.0,
        "sentiment_summary": "Positive culture",
    }
    references = [
        {"title": "Acme overview", "url": "https://acme.com/about", "content": "Overview", "query": "acme"},
        {"title": "Acme news", "url": "https://news.example.com/acme", "content": "News", "query": "acme"},
    ]
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content=json.dumps(extraction))
    controller = make_controller(llm=llm, agent=_agent_returning(analysis, references))

    result = controller.research_company(company.id)

    assert result.id == company.id
    company.refresh_from_db()
    assert company.ai_analysis == analysis
    assert company.last_sentiment_update is not None
    assert company.description == "A software company."
    assert company.founded_year == 2001
    assert company.employee_count_min == 51
    assert company.employee_count_max == 200
    assert company.headquarters_city == "Raleigh"
    assert company.headquarters_state == "NC"
    assert company.headquarters_country == "US"
    assert company.is_public is True
    assert company.stock_symbol == "ACME"
    assert company.funding_status == "b"
    assert float(company.glassdoor_rating) == 4.1
    assert float(company.indeed_rating) == 3.9
    assert company.sentiment_data_points.get("summary") == "Positive culture"
    assert company.careers_page_url == "https://acme.com/careers/jobs"
    assert CompanyResearchLog.objects.filter(company=company).count() == 1
    assert CompanyResearchReferences.objects.filter(company=company).count() == 2


def test_research_company_handles_markdown_wrapped_json(make_controller):
    company = CompanyProfileFactory(name="Globex", website="https://globex.test", careers_page_url="https://globex.test/jobs")
    wrapped = "```json\n" + json.dumps({"description": "Globex does things.", "headquarters_country": "Canada"}) + "\n```"
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content=wrapped)
    controller = make_controller(llm=llm, agent=_agent_returning("Globex analysis", []))

    controller.research_company(company.id)

    company.refresh_from_db()
    assert company.description == "Globex does things."
    assert company.headquarters_country == "CA"
    assert CompanyResearchReferences.objects.filter(company=company).count() == 0


def test_research_company_missing_company_raises(make_controller):
    controller = make_controller()
    with pytest.raises(CompanyProfile.DoesNotExist):
        controller.research_company(999999)


def test_build_research_query_includes_name_and_location(make_controller):
    company = CompanyProfileFactory(
        name="Initech",
        headquarters_city="Austin",
        headquarters_state="TX",
        headquarters_country="United States",
    )
    query = make_controller()._build_research_query(company)
    assert "Initech" in query
    assert "Austin" in query
    assert "TX" in query


# ---------------------------------------------------------------------------
# Careers page discovery
# ---------------------------------------------------------------------------


def test_find_careers_page_returns_existing(make_controller):
    company = CompanyProfileFactory(name="Acme", careers_page_url="https://acme.com/careers")
    assert make_controller()._find_careers_page(company, []) == "https://acme.com/careers"


def test_find_careers_page_from_references(make_controller):
    company = CompanyProfileFactory(name="Acme", website="https://acme.com")
    references = [{"title": "Careers", "url": "https://acme.com/careers", "content": "Apply now"}]
    assert make_controller()._find_careers_page(company, references) == "https://acme.com/careers"


def test_find_careers_page_from_common_patterns(make_controller, no_network):
    no_network.get.return_value = MagicMock(status_code=200, text="")
    company = CompanyProfileFactory(name="Acme", website="https://acme.example.com")
    result = make_controller()._find_careers_page(company, [])
    assert result == "https://careers.example.com/jobs"


def test_find_careers_page_from_search_results(make_controller):
    company = CompanyProfileFactory(name="Acme", website=None)
    tavily = MagicMock()
    tavily.invoke.return_value = {
        "results": [{"url": "https://acme.com/careers/jobs", "title": "Careers", "content": "jobs"}]
    }
    result = make_controller(tavily=tavily)._find_careers_page(company, [])
    assert result == "https://acme.com/careers/jobs"


def test_find_careers_page_from_llm_fallback(make_controller):
    company = CompanyProfileFactory(name="Acme", website=None)
    tavily = MagicMock()
    tavily.invoke.return_value = {"results": []}
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content="https://acme.com/jobs")
    result = make_controller(llm=llm, tavily=tavily)._find_careers_page(company, [])
    assert result == "https://acme.com/jobs"


def test_find_careers_page_returns_none_when_nothing_found(make_controller):
    company = CompanyProfileFactory(name="Acme", website="https://acme.example.com")
    tavily = MagicMock()
    tavily.invoke.return_value = {"results": []}
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content="not a url")
    assert make_controller(llm=llm, tavily=tavily)._find_careers_page(company, []) is None


def test_try_common_careers_patterns_returns_none_on_404(make_controller):
    company = CompanyProfileFactory(name="Acme", website="https://acme.example.com")
    assert make_controller()._try_common_careers_patterns(company.website, company.name) is None


# ---------------------------------------------------------------------------
# Reference / log persistence and small helpers
# ---------------------------------------------------------------------------


def test_save_references_creates_rows(make_controller):
    company = CompanyProfileFactory(name="Acme")
    references = [
        {"title": "Overview", "url": "https://acme.com/about", "content": "About text", "query": "acme"},
        {"title": "", "url": "https://acme.com/news", "content": "A generated reference title", "query": ""},
    ]
    make_controller()._save_references(company, references)

    rows = {r.url: r for r in CompanyResearchReferences.objects.filter(company=company)}
    assert len(rows) == 2
    about = rows["https://acme.com/about"]
    assert about.sentiment == "neutral"
    assert about.content.startswith("Search Query: acme")
    assert rows["https://acme.com/news"].title == "A generated reference title"


def test_log_research_creates_row(make_controller):
    company = CompanyProfileFactory(name="Acme")
    make_controller()._log_research(company, "some research output")
    log = CompanyResearchLog.objects.get(company=company)
    assert log.content == "some research output"


def test_convert_to_country_code(make_controller):
    controller = make_controller()
    assert controller._convert_to_country_code("") is None
    assert controller._convert_to_country_code("US") == "US"
    assert controller._convert_to_country_code("united states") == "US"


def test_convert_to_country_code_uses_llm_for_unknown(make_controller):
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content="zz")
    controller = make_controller(llm=llm)
    assert controller._convert_to_country_code("Freedonia") == "ZZ"


def test_convert_to_country_code_falls_back_to_input(make_controller):
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content="not-a-code")
    controller = make_controller(llm=llm)
    assert controller._convert_to_country_code("Freedonia") == "Freedonia"


def test_extract_json_from_llm_response(make_controller):
    controller = make_controller()
    assert controller._extract_json_from_llm_response('{"a": 1}') == {"a": 1}
    assert controller._extract_json_from_llm_response('```json\n{"a": 2}\n```') == {"a": 2}


def test_extract_domain(make_controller):
    controller = make_controller()
    assert controller._extract_domain("https://acme.com/path") == "acme.com"
    assert controller._extract_domain("https://www.acme.com") == "acme.com"
    assert controller._extract_domain("https://sub.acme.com") == "acme.com"


def test_normalize_search_results(make_controller):
    controller = make_controller()
    assert controller._normalize_search_results({"results": [1, 2]}) == [1, 2]
    assert controller._normalize_search_results({"url": "x"}) == [{"url": "x"}]
    assert controller._normalize_search_results([{"url": "x"}]) == [{"url": "x"}]
    assert controller._normalize_search_results("nope") == []


def test_update_profile_from_analysis_sets_fields(make_controller):
    company = CompanyProfileFactory(name="Acme", careers_page_url="https://acme.com/jobs")
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(
        content=json.dumps({"description": "desc", "founded_year": 1999, "headquarters_country": "Germany"})
    )
    controller = make_controller(llm=llm)
    controller._update_profile_from_analysis(company, "analysis text", [])
    company.refresh_from_db()
    assert company.description == "desc"
    assert company.founded_year == 1999
    assert company.headquarters_country == "DE"


# ---------------------------------------------------------------------------
# LinkedInProfileFinder helpers
# ---------------------------------------------------------------------------


def test_extract_and_clean_handle():
    finder = controllers.LinkedInProfileFinder()
    url = "https://www.linkedin.com/in/ada-lovelace/?trk=abc"
    assert finder._extract_handle_from_url(url) == "ada-lovelace"
    assert finder._clean_profile_url(url) == "https://www.linkedin.com/in/ada-lovelace"
    assert finder._extract_handle_from_url("https://example.com") is None


def test_calculate_name_match_in_url():
    finder = controllers.LinkedInProfileFinder()
    assert finder._calculate_name_match_in_url("https://www.linkedin.com/in/ada-lovelace", "Ada", "Lovelace") == 1.0
    assert finder._calculate_name_match_in_url("https://www.linkedin.com/in/lovelace-ada", "Ada", "Lovelace") == 0.95
    assert finder._calculate_name_match_in_url("https://example.com/x", "Ada", "Lovelace") == 0.0


def test_calculate_profile_match_score_caps_at_max():
    finder = controllers.LinkedInProfileFinder()
    score = finder._calculate_profile_match_score(
        "https://www.linkedin.com/in/ada-lovelace", "Ada Lovelace at Acme", "Ada", "Lovelace", "Acme"
    )
    assert score == controllers.LinkedInProfileFinder.MAX_SCORE


def test_extract_linkedin_profiles_from_html():
    finder = controllers.LinkedInProfileFinder()
    html = (
        '<html><body><a href="https://www.linkedin.com/in/ada-lovelace/">'
        "Ada Lovelace - Recruiter at Acme</a></body></html>"
    )
    profiles = finder._extract_linkedin_profiles(html, "Ada", "Lovelace", "Acme")
    assert len(profiles) == 1
    assert profiles[0]["url"] == "https://www.linkedin.com/in/ada-lovelace"
    assert profiles[0]["match"] > 0


def test_prioritize_pages_orders_direct_profile_first():
    finder = controllers.LinkedInProfileFinder()
    results = [
        {"url": "https://example.com/blog", "title": "Blog", "snippet": "nope", "source": "duckduckgo"},
        {
            "url": "https://www.linkedin.com/in/ada-lovelace",
            "title": "Ada Lovelace",
            "snippet": "Recruiter at Acme",
            "source": "duckduckgo",
        },
    ]
    ordered = finder._prioritize_pages(results, "Ada", "Lovelace", "Acme")
    assert ordered[0]["url"].endswith("/in/ada-lovelace")


def test_rank_profiles_computes_confidence():
    finder = controllers.LinkedInProfileFinder()
    ranked = finder._rank_profiles(
        [
            {"url": "https://www.linkedin.com/in/a", "match": 24.0, "source_type": "direct_url"},
            {"url": "https://www.linkedin.com/in/b", "match": 6.0, "source_type": "extracted"},
        ]
    )
    assert ranked[0]["confidence"] == "100%"
    assert ranked[0]["url"].endswith("/in/a")


def test_find_profile_returns_best_match(monkeypatch):
    finder = controllers.LinkedInProfileFinder()
    monkeypatch.setattr(
        finder,
        "_perform_duckduckgo_search",
        lambda *a, **k: [
            {
                "title": "Ada Lovelace",
                "url": "https://www.linkedin.com/in/ada-lovelace",
                "snippet": "Recruiter at Acme",
                "source": "duckduckgo",
            }
        ],
    )
    result = finder.find_profile("Ada", "Lovelace", company="Acme", search_engine="duckduckgo")
    assert result is not None
    assert result["handle"] == "ada-lovelace"
    assert result["url"] == "https://www.linkedin.com/in/ada-lovelace"


def test_find_profile_requires_names():
    finder = controllers.LinkedInProfileFinder()
    assert finder.find_profile("", "Lovelace") is None


def test_perform_tavily_search_filters_to_profile_urls(monkeypatch, settings):
    settings.TAVILY_API_KEY = "test-key"
    fake_client = MagicMock()
    fake_client.search.return_value = {
        "results": [
            {"url": "https://www.linkedin.com/in/ada-lovelace", "title": "Ada", "content": "x"},
            {"url": "https://example.com/other", "title": "Other", "content": "y"},
        ]
    }
    monkeypatch.setattr(controllers, "TavilyClient", MagicMock(return_value=fake_client))

    finder = controllers.LinkedInProfileFinder()
    results = finder._perform_tavily_search("Ada", "Lovelace", "Acme")

    assert len(results) == 1
    assert results[0]["url"] == "https://www.linkedin.com/in/ada-lovelace"
    assert results[0]["source"] == "tavily"


# ---------------------------------------------------------------------------
# EmployeeResearchController
# ---------------------------------------------------------------------------


def test_employee_controller_requires_company_profile():
    with pytest.raises(TypeError):
        controllers.EmployeeResearchController("not-a-company", MagicMock())


def test_employee_controller_requires_client():
    company = CompanyProfileFactory(name="Acme")
    with pytest.raises(ValueError):
        controllers.EmployeeResearchController(company, None)


def test_employee_controller_creates_company_roles():
    company = CompanyProfileFactory(name="Acme")
    controllers.EmployeeResearchController(company, MagicMock())
    assert CompanyRole.objects.filter(name="Executive").exists()
    assert CompanyRole.objects.filter(name="Recruiter").exists()
    assert CompanyRole.objects.filter(name="Hiring Manager").exists()


def test_employee_controller_handles_missing_job():
    company = CompanyProfileFactory(name="Acme")
    controller = controllers.EmployeeResearchController(company, MagicMock(), job_id=999999)
    assert controller.job is None


@pytest.mark.parametrize(
    ("count", "expected"),
    [(10, "small"), (100, "medium"), (5000, "large"), (None, "medium")],
)
def test_get_company_size_category(count, expected):
    company = CompanyProfileFactory(name="Acme", employee_count_max=count)
    controller = controllers.EmployeeResearchController(company, MagicMock())
    assert controller._get_company_size_category() == expected


def test_get_target_role_keywords_by_size():
    company = CompanyProfileFactory(name="Acme", employee_count_max=10)
    controller = controllers.EmployeeResearchController(company, MagicMock())
    small = controller._get_target_role_keywords("small")
    assert "executive" in small
    assert "recruiter" in small
    large = controller._get_target_role_keywords("large")
    assert "executive" not in large


def test_generate_placeholder_email_variants():
    company = CompanyProfileFactory(name="Acme Corp")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    assert (
        controller._generate_placeholder_email("Ada", "Lovelace", "Acme Corp", "urn:li:profile:ABC12345XYZ")
        == "ada.lovelace.ABC12345@acmecorp.fartemis.placeholder"
    )
    from_url = controller._generate_placeholder_email(
        "Ada", "Lovelace", "Acme Corp", "https://www.linkedin.com/in/ada-lovelace"
    )
    assert from_url == "ada.lovelace.ada-love@acmecorp.fartemis.placeholder"
    fallback = controller._generate_placeholder_email("Ada", "Lovelace", "Acme Corp")
    assert fallback.startswith("ada.lovelace.")
    assert fallback.endswith("@acmecorp.fartemis.placeholder")


def test_deduplicate_employees_merges_records():
    company = CompanyProfileFactory(name="Acme")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    employees = [
        {
            "first_name": "ada",
            "last_name": "lovelace",
            "linkedin_urn": "urn:li:profile:1",
            "job_title": "Recruiter",
            "influence_score": 5,
        },
        {
            "first_name": "ada",
            "last_name": "lovelace",
            "linkedin_urn": "urn:li:profile:1",
            "linkedin_url": "https://www.linkedin.com/in/ada",
            "influence_score": 8,
        },
    ]
    result = controller._deduplicate_employees(employees)
    assert len(result) == 1
    assert result[0]["first_name"] == "Ada"
    assert result[0]["job_title"] == "Recruiter"
    assert result[0]["linkedin_url"] == "https://www.linkedin.com/in/ada"
    assert result[0]["influence_score"] == 8


def test_validate_profile_against_target_match():
    company = CompanyProfileFactory(name="Acme Corporation")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    profile = {
        "experience": [{"companyName": "Acme Corporation", "title": "Senior Recruiter"}],
        "firstName": "Ada",
        "lastName": "Lovelace",
        "entityUrn": "urn:li:profile:1",
        "publicIdentifier": "ada",
        "summary": "hi",
        "linkedin_profile_url": "https://www.linkedin.com/in/ada",
    }
    out = controller._validate_profile_against_target(profile, ["Recruiter"])
    assert out is not None
    assert out["job_title"] == "Senior Recruiter"
    assert out["first_name"] == "Ada"


def test_validate_profile_against_target_rejects_other_company():
    company = CompanyProfileFactory(name="Acme Corporation")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    profile = {
        "experience": [{"companyName": "Totally Different Org", "title": "Recruiter"}],
        "firstName": "Ada",
        "lastName": "Lovelace",
    }
    assert controller._validate_profile_against_target(profile, ["Recruiter"]) is None


def test_create_or_update_users_is_idempotent():
    company = CompanyProfileFactory(name="Acme Corporation")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    employees = [
        {
            "first_name": "Ada",
            "last_name": "Lovelace",
            "linkedin_url": "https://www.linkedin.com/in/ada-lovelace",
            "linkedin_urn": "urn:li:profile:ABC",
            "linkedin_public_id": "ada-lovelace",
            "job_title": "Senior Recruiter",
            "mapped_role": None,
            "influence_score": 8,
            "source": "linkedin_profile_fetch",
        }
    ]

    users = controller._create_or_update_users(employees)

    assert len(users) == 1
    user = users[0]
    assert user.first_name == "Ada"
    assert user.last_name == "Lovelace"
    assert user.linkedin_handle == "ada-lovelace"
    association = UserCompanyAssociation.objects.get(user=user, company=company)
    assert association.job_title == "Senior Recruiter"
    assert association.influence_level == 8
    assert association.relationship_status == "to_contact"
    assert ContactMethodType.objects.filter(name="LinkedIn Profile").exists()
    assert UserContactMethod.objects.filter(
        user=user, value="https://www.linkedin.com/in/ada-lovelace"
    ).exists()
    assert UserSourceLink.objects.filter(
        user=user, url="https://www.linkedin.com/in/ada-lovelace", source_type="linkedin"
    ).exists()

    controller._create_or_update_users(employees)
    assert User.objects.filter(linkedin_handle="ada-lovelace").count() == 1
    assert UserCompanyAssociation.objects.filter(user=user, company=company).count() == 1


def test_find_company_employees_returns_empty_without_urls(monkeypatch):
    company = CompanyProfileFactory(name="Acme")
    controller = controllers.EmployeeResearchController(company, MagicMock())
    monkeypatch.setattr(controller, "_search_for_role_profiles", lambda keywords: [])
    assert controller.find_company_employees() == []
