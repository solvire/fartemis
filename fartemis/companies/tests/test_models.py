"""Functional tests for the companies data-layer models.

Covers CompanyProfile, CompanyRole, UserCompanyAssociation, Industry,
CompanyIndustry, Technology, CompanyTechnology, the research reference/log
models, and the module constants. Real rows are created against the test
PostgreSQL and assertions are made on persisted state.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db import transaction

import pytest

from fartemis.companies import constants
from fartemis.companies.models import CompanyIndustry
from fartemis.companies.models import CompanyProfile
from fartemis.companies.models import CompanyResearchLog
from fartemis.companies.models import CompanyResearchReferences
from fartemis.companies.models import CompanyRole
from fartemis.companies.models import CompanyTechnology
from fartemis.companies.models import Industry
from fartemis.companies.models import Technology
from fartemis.companies.models import UserCompanyAssociation
from fartemis.companies.tests.factories import CompanyProfileFactory
from fartemis.companies.tests.factories import CompanyResearchLogFactory
from fartemis.companies.tests.factories import CompanyResearchReferencesFactory
from fartemis.companies.tests.factories import CompanyRoleFactory
from fartemis.companies.tests.factories import IndustryFactory
from fartemis.companies.tests.factories import TechnologyFactory
from fartemis.companies.tests.factories import UserCompanyAssociationFactory
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


class TestCompanyProfileDefaults:
    def test_defaults_are_applied(self):
        company = CompanyProfileFactory()
        assert company.open_jobs_count == 0
        assert company.is_public is False
        assert company.funding_rounds == []
        assert company.recent_news == []
        assert company.social_media_handles == {}
        assert company.sentiment_data_points == {}
        assert company.employee_count_min is None
        assert company.employee_count_max is None

    def test_str_is_name(self):
        company = CompanyProfileFactory(name="Acme Corporation")
        assert str(company) == "Acme Corporation"


class TestEmployeeSizeDisplay:
    def test_both_bounds_render_a_range_with_thousands_separators(self):
        company = CompanyProfileFactory(
            employee_count_min=1000,
            employee_count_max=5000,
        )
        assert company.employee_size_display == "1,000 - 5,000"

    def test_min_only_renders_open_ended(self):
        company = CompanyProfileFactory(
            employee_count_min=250,
            employee_count_max=None,
        )
        assert company.employee_size_display == "250+"

    def test_max_only_renders_upper_bound(self):
        company = CompanyProfileFactory(
            employee_count_min=None,
            employee_count_max=75,
        )
        assert company.employee_size_display == "Up to 75"

    def test_no_bounds_renders_unknown(self):
        company = CompanyProfileFactory(
            employee_count_min=None,
            employee_count_max=None,
        )
        assert company.employee_size_display == "Unknown"

    def test_boundaries_of_zero_are_treated_as_unknown(self):
        company = CompanyProfileFactory(
            employee_count_min=0,
            employee_count_max=0,
        )
        assert company.employee_size_display == "Unknown"


class TestCompanyIndustryPrimaryUniqueness:
    def test_saving_a_new_primary_demotes_the_existing_primary(self):
        company = CompanyProfileFactory()
        first = CompanyIndustry.objects.create(
            company=company,
            industry=IndustryFactory(),
            is_primary=True,
        )
        second = CompanyIndustry.objects.create(
            company=company,
            industry=IndustryFactory(),
            is_primary=True,
        )

        first.refresh_from_db()
        second.refresh_from_db()
        assert first.is_primary is False
        assert second.is_primary is True
        assert (
            CompanyIndustry.objects.filter(company=company, is_primary=True).count()
            == 1
        )

    def test_saving_a_non_primary_keeps_the_existing_primary(self):
        company = CompanyProfileFactory()
        primary = CompanyIndustry.objects.create(
            company=company,
            industry=IndustryFactory(),
            is_primary=True,
        )
        CompanyIndustry.objects.create(
            company=company,
            industry=IndustryFactory(),
            is_primary=False,
        )

        primary.refresh_from_db()
        assert primary.is_primary is True

    def test_primary_is_scoped_per_company(self):
        company_a = CompanyProfileFactory()
        company_b = CompanyProfileFactory()
        primary_a = CompanyIndustry.objects.create(
            company=company_a,
            industry=IndustryFactory(),
            is_primary=True,
        )
        primary_b = CompanyIndustry.objects.create(
            company=company_b,
            industry=IndustryFactory(),
            is_primary=True,
        )

        primary_a.refresh_from_db()
        primary_b.refresh_from_db()
        assert primary_a.is_primary is True
        assert primary_b.is_primary is True

    def test_company_and_industry_are_unique_together(self):
        company = CompanyProfileFactory()
        industry = IndustryFactory()
        CompanyIndustry.objects.create(company=company, industry=industry)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                CompanyIndustry.objects.create(company=company, industry=industry)

    def test_str_renders_company_and_industry(self):
        company = CompanyProfileFactory(name="Acme")
        industry = IndustryFactory(name="Software")
        link = CompanyIndustry.objects.create(company=company, industry=industry)
        assert str(link) == "Acme - Software"


class TestUserCompanyAssociation:
    def test_user_company_job_title_are_unique_together(self):
        association = UserCompanyAssociationFactory()
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                UserCompanyAssociation.objects.create(
                    user=association.user,
                    company=association.company,
                    job_title=association.job_title,
                )

    def test_same_user_and_company_with_a_different_title_is_allowed(self):
        association = UserCompanyAssociationFactory(job_title="Engineer")
        other = UserCompanyAssociation.objects.create(
            user=association.user,
            company=association.company,
            job_title="Manager",
        )
        assert other.pk is not None
        assert (
            UserCompanyAssociation.objects.filter(
                user=association.user,
                company=association.company,
            ).count()
            == 2
        )

    def test_influence_level_below_range_is_invalid(self):
        association = UserCompanyAssociation(
            user=UserFactory(),
            company=CompanyProfileFactory(),
            influence_level=0,
        )
        with pytest.raises(ValidationError) as exc_info:
            association.full_clean()
        assert "influence_level" in exc_info.value.message_dict

    def test_influence_level_above_range_is_invalid(self):
        association = UserCompanyAssociation(
            user=UserFactory(),
            company=CompanyProfileFactory(),
            influence_level=11,
        )
        with pytest.raises(ValidationError) as exc_info:
            association.full_clean()
        assert "influence_level" in exc_info.value.message_dict

    def test_influence_level_bounds_are_valid(self):
        for level in (1, 10):
            association = UserCompanyAssociation(
                user=UserFactory(),
                company=CompanyProfileFactory(),
                influence_level=level,
            )
            association.full_clean()

    def test_default_relationship_status(self):
        association = UserCompanyAssociationFactory()
        assert association.relationship_status == "to_contact"

    def test_str_with_title(self):
        association = UserCompanyAssociationFactory(job_title="CTO")
        assert (
            str(association)
            == f"{association.user} at {association.company} - CTO"
        )

    def test_str_without_title_falls_back(self):
        association = UserCompanyAssociationFactory(job_title=None)
        assert (
            str(association)
            == f"{association.user} at {association.company} - No title"
        )


class TestSimpleModelStr:
    def test_company_role_str(self):
        assert str(CompanyRoleFactory(name="Recruiter")) == "Recruiter"

    def test_industry_str(self):
        assert str(IndustryFactory(name="Fintech")) == "Fintech"

    def test_technology_str(self):
        assert str(TechnologyFactory(name="Python")) == "Python"

    def test_research_reference_str_includes_title_and_sentiment(self):
        reference = CompanyResearchReferencesFactory(
            title="Glassdoor reviews",
            sentiment=constants.CompanyReviewSentiment.POSITIVE,
        )
        assert str(reference) == "Glassdoor reviews - positive"

    def test_research_log_str_is_company(self):
        log = CompanyResearchLogFactory()
        assert str(log) == str(log.company)

    def test_company_technology_str(self):
        company = CompanyProfileFactory(name="Acme")
        technology = TechnologyFactory(name="PostgreSQL")
        link = CompanyTechnology.objects.create(company=company, technology=technology)
        assert str(link) == "Acme - PostgreSQL"


class TestConstants:
    def test_funding_status_choices_cover_every_series(self):
        codes = {code for code, _label in constants.FundingStatus.CHOICES}
        assert codes == {
            "bootstrapped",
            "seed",
            "a",
            "b",
            "c",
            "d",
            "e",
            "f",
        }

    def test_review_sentiment_choices(self):
        assert constants.CompanyReviewSentiment.CHOICES == (
            ("positive", "Positive"),
            ("neutral", "Neutral"),
            ("negative", "Negative"),
        )

    def test_country_code_mapping_has_us_aliases(self):
        assert constants.COUNTRY_CODE_MAPPING["united states"] == "US"
        assert constants.COUNTRY_CODE_MAPPING["usa"] == "US"
        assert constants.COUNTRY_CODE_MAPPING["uk"] == "GB"

    def test_funding_status_accepts_a_declared_choice(self):
        company = CompanyProfileFactory(
            funding_status=constants.FundingStatus.SERIES_A,
        )
        company.full_clean()
        company.refresh_from_db()
        assert company.funding_status == "a"


class TestRelatedModelBasics:
    def test_research_reference_is_linked_to_company(self):
        company = CompanyProfileFactory()
        reference = CompanyResearchReferences.objects.create(
            company=company,
            title="News",
            url="https://example.com/news",
        )
        assert list(company.research_references.all()) == [reference]

    def test_research_log_is_linked_to_company(self):
        company = CompanyProfileFactory()
        log = CompanyResearchLog.objects.create(company=company, content="notes")
        assert list(company.research_logs.all()) == [log]

    def test_role_protects_user_association_delete(self):
        role = CompanyRoleFactory()
        UserCompanyAssociationFactory(role=role)
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                role.delete()

    def test_company_profile_delete_cascades_industry_links(self):
        company = CompanyProfileFactory()
        CompanyIndustry.objects.create(
            company=company,
            industry=IndustryFactory(),
        )
        company_pk = company.pk
        company.delete()
        assert not CompanyIndustry.objects.filter(company_id=company_pk).exists()
