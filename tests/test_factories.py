"""Smoke test: every shared factory can create a real row.

Guards the shared factories in ``fartemis/<app>/tests/factories.py`` so the
domain test suites start from working fixtures.
"""

from __future__ import annotations

import pytest

from fartemis.companies.tests.factories import CompanyProfileFactory
from fartemis.companies.tests.factories import CompanyResearchLogFactory
from fartemis.companies.tests.factories import CompanyResearchReferencesFactory
from fartemis.companies.tests.factories import CompanyRoleFactory
from fartemis.companies.tests.factories import IndustryFactory
from fartemis.companies.tests.factories import TechnologyFactory
from fartemis.companies.tests.factories import UserCompanyAssociationFactory
from fartemis.jobboards.tests.factories import FeedFetchLogFactory
from fartemis.jobboards.tests.factories import FeedItemFactory
from fartemis.jobboards.tests.factories import FeedSourceFactory
from fartemis.jobboards.tests.factories import JobApplicationFactory
from fartemis.jobboards.tests.factories import JobFactory
from fartemis.jobboards.tests.factories import JobSearchQueryFactory
from fartemis.social.tests.factories import CommunicationLogFactory
from fartemis.social.tests.factories import CompanySocialProfileFactory
from fartemis.social.tests.factories import DocumentationEntryFactory
from fartemis.social.tests.factories import PublishContentFactory
from fartemis.social.tests.factories import SocialPlatformFactory
from fartemis.social.tests.factories import SocialPostFactory
from fartemis.social.tests.factories import UserSocialProfileFactory

pytestmark = pytest.mark.django_db

FACTORIES = [
    CompanyProfileFactory,
    CompanyRoleFactory,
    IndustryFactory,
    TechnologyFactory,
    UserCompanyAssociationFactory,
    CompanyResearchReferencesFactory,
    CompanyResearchLogFactory,
    JobSearchQueryFactory,
    JobFactory,
    JobApplicationFactory,
    FeedSourceFactory,
    FeedItemFactory,
    FeedFetchLogFactory,
    SocialPlatformFactory,
    UserSocialProfileFactory,
    CompanySocialProfileFactory,
    SocialPostFactory,
    PublishContentFactory,
    CommunicationLogFactory,
    DocumentationEntryFactory,
]


@pytest.mark.parametrize("factory", FACTORIES)
def test_factory_creates_a_row(factory):
    instance = factory()
    assert instance.pk is not None
