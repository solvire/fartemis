"""Shared factories for the jobboards app tests."""

from factory import Faker
from factory import Sequence
from factory import SubFactory
from factory.django import DjangoModelFactory

from fartemis.jobboards.constants import JobSource
from fartemis.jobboards.models import FeedFetchLog
from fartemis.jobboards.models import FeedItem
from fartemis.jobboards.models import FeedSource
from fartemis.jobboards.models import Job
from fartemis.jobboards.models import JobApplication
from fartemis.jobboards.models import JobSearchQuery
from fartemis.users.tests.factories import UserFactory


class JobSearchQueryFactory(DjangoModelFactory):
    query = Faker("job")
    user = SubFactory(UserFactory)

    class Meta:
        model = JobSearchQuery


class JobFactory(DjangoModelFactory):
    title = Faker("job")
    company_name = Faker("company")
    description = Faker("paragraph")
    url = Faker("url")
    source = JobSource.LINKEDIN
    user = SubFactory(UserFactory)

    class Meta:
        model = Job


class JobApplicationFactory(DjangoModelFactory):
    job = SubFactory(JobFactory)
    user = SubFactory(UserFactory)

    class Meta:
        model = JobApplication


class FeedSourceFactory(DjangoModelFactory):
    name = Sequence(lambda n: f"Feed {n}")
    url = Faker("url")

    class Meta:
        model = FeedSource


class FeedItemFactory(DjangoModelFactory):
    guid = Sequence(lambda n: f"guid-{n}")
    source = SubFactory(FeedSourceFactory)

    class Meta:
        model = FeedItem


class FeedFetchLogFactory(DjangoModelFactory):
    source = SubFactory(FeedSourceFactory)

    class Meta:
        model = FeedFetchLog
