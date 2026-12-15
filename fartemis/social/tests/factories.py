"""Shared factories for the social app tests."""

from django.utils import timezone
from factory import Faker
from factory import LazyFunction
from factory import Sequence
from factory import SubFactory
from factory.django import DjangoModelFactory

from fartemis.companies.tests.factories import CompanyProfileFactory
from fartemis.social.constants import Social
from fartemis.social.models import CommunicationLog
from fartemis.social.models import CompanySocialProfile
from fartemis.social.models import DocumentationEntry
from fartemis.social.models import PublishContent
from fartemis.social.models import SocialPlatform
from fartemis.social.models import SocialPost
from fartemis.social.models import UserSocialProfile
from fartemis.users.tests.factories import UserFactory


class SocialPlatformFactory(DjangoModelFactory):
    name = Sequence(lambda n: f"Platform {n}")
    base_url = Faker("url")

    class Meta:
        model = SocialPlatform


class UserSocialProfileFactory(DjangoModelFactory):
    user = SubFactory(UserFactory)
    platform = SubFactory(SocialPlatformFactory)
    username = Sequence(lambda n: f"user{n}")

    class Meta:
        model = UserSocialProfile


class CompanySocialProfileFactory(DjangoModelFactory):
    company = SubFactory(CompanyProfileFactory)
    platform = SubFactory(SocialPlatformFactory)
    username = Sequence(lambda n: f"company{n}")

    class Meta:
        model = CompanySocialProfile


class SocialPostFactory(DjangoModelFactory):
    company = SubFactory(CompanyProfileFactory)
    platform = SubFactory(SocialPlatformFactory)
    post_url = Faker("url")
    post_date = LazyFunction(timezone.now)

    class Meta:
        model = SocialPost


class PublishContentFactory(DjangoModelFactory):
    title = Faker("sentence")
    body = Faker("paragraph")

    class Meta:
        model = PublishContent


class CommunicationLogFactory(DjangoModelFactory):
    platform = Social.BLUESKY

    class Meta:
        model = CommunicationLog


class DocumentationEntryFactory(DjangoModelFactory):
    title = Faker("sentence")
    content = Faker("paragraph")

    class Meta:
        model = DocumentationEntry
