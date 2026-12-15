"""Functional tests for the companies mapper layer.

Exercises CompanyMapper's raw-dict-to-model mapping and company lookup logic
against the real test PostgreSQL. No external HTTP is involved: the LinkedIn
client is never initialized on these paths because the fixtures omit a
LinkedIn id or the client is not reachable.
"""

import pytest

from fartemis.companies.mappers import CompanyMapper
from fartemis.companies.models import CompanyProfile
from fartemis.companies.tests.factories import CompanyProfileFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def mapper():
    return CompanyMapper()


class TestNormalizeCompanyName:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Acme Corporation", "acme"),
            ("Foo, Inc.", "foo"),
            ("Bar LLC", "bar"),
            ("Baz Holdings", "baz"),
            ("The Widget Company", "the widget"),
            ("  Spaced   Out  ", "spaced out"),
            ("A&B Co.", "a b"),
        ],
    )
    def test_suffixes_and_punctuation_are_stripped(self, mapper, raw, expected):
        assert mapper._normalize_company_name(raw) == expected

    def test_empty_name_returns_empty_string(self, mapper):
        assert mapper._normalize_company_name("") == ""
        assert mapper._normalize_company_name(None) == ""


class TestExtractCompanyInfoFromJob:
    def test_web_compact_recipe(self, mapper):
        job_data = {
            "job_details": {
                "companyDetails": {
                    "com.linkedin.voyager.deco.jobs.web.shared"
                    ".WebCompactJobPostingCompany": {
                        "company": "urn:li:company:12345",
                        "companyResolutionResult": {
                            "name": "Acme",
                            "url": "https://www.acme.com",
                            "entityUrn": "urn:li:fs_normalized_company:999",
                        },
                    }
                }
            }
        }
        info = mapper._extract_company_info_from_job(job_data)
        assert info["name"] == "Acme"
        assert info["website"] == "https://www.acme.com"
        assert info["linkedin_id"] == "12345"

    def test_traditional_company_details(self, mapper):
        job_data = {
            "job_details": {
                "companyDetails": {
                    "name": "Beta Systems",
                    "company": {"entityUrn": "urn:li:fs_normalized_company:222"},
                    "companyUrl": "https://www.beta.com",
                    "headquarter": {
                        "city": "Austin",
                        "country": "United States",
                    },
                }
            }
        }
        info = mapper._extract_company_info_from_job(job_data)
        assert info["name"] == "Beta Systems"
        assert info["website"] == "https://www.beta.com"
        assert info["linkedin_id"] == "222"
        assert info["headquarters_city"] == "Austin"
        assert info["headquarters_country"] == "United States"

    def test_job_summary_company_name_fallback(self, mapper):
        job_data = {"job_summary": {"companyName": "Gamma Labs"}}
        info = mapper._extract_company_info_from_job(job_data)
        assert info["name"] == "Gamma Labs"
        assert info["linkedin_id"] is None

    def test_empty_job_data_yields_no_name(self, mapper):
        info = mapper._extract_company_info_from_job({})
        assert info["name"] is None
        assert info["website"] is None


class TestCreateCompanyFromLinkedInData:
    def test_full_linkedin_payload_maps_to_model_fields(self, mapper):
        company_data = {
            "name": "Acme",
            "website": "https://www.acme.com",
            "description": {"text": "A fine company"},
            "foundedOn": {"year": 1999},
            "staffCountRange": {"start": 10, "end": 50},
            "headquarter": {"city": "New York", "country": "United States"},
            "companyType": "PUBLIC_COMPANY",
            "id": "555",
        }
        company = mapper._create_company_from_linkedin_data(company_data)

        assert company.pk is not None
        assert company.name == "Acme"
        assert company.website == "https://www.acme.com"
        assert company.description == "A fine company"
        assert company.founded_year == 1999
        assert company.employee_count_min == 10
        assert company.employee_count_max == 50
        assert company.headquarters_city == "New York"
        assert company.headquarters_country == "United States"
        assert company.is_public is True
        assert company.linkedin_id == "555"
        assert company.notes == "LinkedIn ID: 555"

    def test_description_as_plain_string(self, mapper):
        company = mapper._create_company_from_linkedin_data(
            {"name": "Plain", "description": "just text", "id": "1"}
        )
        assert company.description == "just text"

    def test_staff_count_integer_becomes_min(self, mapper):
        company = mapper._create_company_from_linkedin_data(
            {"name": "Counted", "staffCount": 42, "id": "1"}
        )
        assert company.employee_count_min == 42
        assert company.employee_count_max is None

    def test_employee_count_range_is_used_when_staff_range_absent(self, mapper):
        company = mapper._create_company_from_linkedin_data(
            {
                "name": "Ranged",
                "employeeCountRange": {"start": 100, "end": 200},
                "id": "1",
            }
        )
        assert company.employee_count_min == 100
        assert company.employee_count_max == 200

    def test_entity_urn_is_used_when_id_absent(self, mapper):
        company = mapper._create_company_from_linkedin_data(
            {"name": "Urn Co", "entityUrn": "urn:li:fs_normalized_company:777"}
        )
        assert company.linkedin_id == "777"
        assert company.notes == "LinkedIn ID: 777"

    def test_missing_name_falls_back_to_unknown_company(self, mapper):
        company = mapper._create_company_from_linkedin_data({"id": "1"})
        assert company.name == "Unknown Company"
        assert company.linkedin_id == "1"

    @pytest.mark.xfail(
        reason=(
            "BUG mappers.py:360 passes linkedin_id=None to CompanyProfile, whose "
            "column is NOT NULL (models.py:28, migration 0003). Payloads without "
            "an id/entityUrn raise IntegrityError instead of creating a company."
        ),
        raises=Exception,
        strict=False,
    )
    def test_payload_without_linkedin_id_creates_company(self, mapper):
        company = mapper._create_company_from_linkedin_data({"name": "No Id"})
        assert company.pk is not None
        assert company.linkedin_id == ""


class TestCreateCompanyFromJobData:
    def test_maps_basic_fields(self, mapper):
        company = mapper._create_company_from_job_data(
            {
                "name": "Job Co",
                "website": "https://job.co",
                "headquarters_city": "Denver",
                "headquarters_country": "United States",
                "linkedin_id": "888",
            }
        )
        assert company.pk is not None
        assert company.name == "Job Co"
        assert company.website == "https://job.co"
        assert company.headquarters_city == "Denver"
        assert company.headquarters_country == "United States"
        assert company.notes == "LinkedIn ID: 888"

    def test_no_linkedin_id_leaves_notes_empty(self, mapper):
        company = mapper._create_company_from_job_data({"name": "No Id Co"})
        assert company.notes is None


class TestFindExistingCompany:
    def test_exact_case_insensitive_match(self, mapper):
        existing = CompanyProfileFactory(name="Acme Corporation")
        found = mapper._find_existing_company({"name": "acme corporation"})
        assert found == existing

    def test_normalized_match_ignores_legal_suffix(self, mapper):
        existing = CompanyProfileFactory(name="Acme")
        found = mapper._find_existing_company({"name": "Acme Inc."})
        assert found == existing

    def test_fuzzy_match_above_threshold(self, mapper):
        existing = CompanyProfileFactory(name="Foo Bar Baz")
        found = mapper._find_existing_company({"name": "Foo Bar Bazz"})
        assert found == existing

    def test_no_match_returns_none(self, mapper):
        CompanyProfileFactory(name="Totally Different")
        assert mapper._find_existing_company({"name": "Zzz Qqq"}) is None

    def test_missing_name_returns_none(self, mapper):
        assert mapper._find_existing_company({"name": None}) is None


class TestFindBestFuzzyMatch:
    def test_returns_company_and_score(self, mapper):
        existing = CompanyProfileFactory(name="Microsoft")
        match, score = mapper._find_best_fuzzy_match("Microsft")
        assert match == existing
        assert score > 0.8

    def test_empty_name_returns_none_and_zero(self, mapper):
        assert mapper._find_best_fuzzy_match("") == (None, 0.0)


class TestGetOrCreateCompany:
    def test_returns_existing_company_without_creating(self, mapper):
        existing = CompanyProfileFactory(name="Acme")
        result = mapper.get_or_create_company(
            {"job_details": {"companyDetails": {"name": "Acme"}}}
        )
        assert result == existing
        assert CompanyProfile.objects.filter(name="Acme").count() == 1

    def test_creates_company_from_job_data(self, mapper):
        before = CompanyProfile.objects.count()
        result = mapper.get_or_create_company(
            {
                "job_details": {
                    "companyDetails": {
                        "name": "Fresh Co",
                        "companyUrl": "https://fresh.co",
                    }
                }
            }
        )
        assert result is not None
        assert result.name == "Fresh Co"
        assert result.website == "https://fresh.co"
        assert CompanyProfile.objects.count() == before + 1

    def test_missing_name_returns_none(self, mapper):
        assert mapper.get_or_create_company({}) is None
