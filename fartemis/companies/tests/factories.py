"""Shared factories for the companies app tests."""

from factory import Faker
from factory import Sequence
from factory import SubFactory
from factory.django import DjangoModelFactory

from fartemis.companies.models import CompanyProfile
from fartemis.companies.models import CompanyResearchLog
from fartemis.companies.models import CompanyResearchReferences
from fartemis.companies.models import CompanyRole
from fartemis.companies.models import Industry
from fartemis.companies.models import Technology
from fartemis.companies.models import UserCompanyAssociation
from fartemis.users.tests.factories import UserFactory


class CompanyProfileFactory(DjangoModelFactory):
    name = Faker("company")
    website = Faker("url")

    class Meta:
        model = CompanyProfile


class CompanyRoleFactory(DjangoModelFactory):
    name = Sequence(lambda n: f"Role {n}")

    class Meta:
        model = CompanyRole


class IndustryFactory(DjangoModelFactory):
    name = Sequence(lambda n: f"Industry {n}")

    class Meta:
        model = Industry


class TechnologyFactory(DjangoModelFactory):
    name = Sequence(lambda n: f"Technology {n}")
    category = "Programming Language"

    class Meta:
        model = Technology


class UserCompanyAssociationFactory(DjangoModelFactory):
    user = SubFactory(UserFactory)
    company = SubFactory(CompanyProfileFactory)
    job_title = Faker("job")

    class Meta:
        model = UserCompanyAssociation


class CompanyResearchReferencesFactory(DjangoModelFactory):
    company = SubFactory(CompanyProfileFactory)
    title = Faker("sentence")
    url = Faker("url")

    class Meta:
        model = CompanyResearchReferences


class CompanyResearchLogFactory(DjangoModelFactory):
    company = SubFactory(CompanyProfileFactory)
    content = Faker("paragraph")

    class Meta:
        model = CompanyResearchLog
