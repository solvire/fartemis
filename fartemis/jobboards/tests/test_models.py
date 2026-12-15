"""Functional tests for the jobboards models.

Covers field defaults, unique_together constraints (Job source/source_id/user;
FeedItem source/guid), __str__ behaviour, and JobSearchQuery.execute.
"""

import sys
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from django.db import IntegrityError
from django.db import transaction

from fartemis.jobboards.constants import JobSource
from fartemis.jobboards.models import FeedItem
from fartemis.jobboards.models import Job
from fartemis.jobboards.tests.factories import FeedFetchLogFactory
from fartemis.jobboards.tests.factories import FeedItemFactory
from fartemis.jobboards.tests.factories import FeedSourceFactory
from fartemis.jobboards.tests.factories import JobFactory
from fartemis.jobboards.tests.factories import JobSearchQueryFactory
from fartemis.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Field defaults
# ---------------------------------------------------------------------------


def test_job_field_defaults():
    job = JobFactory()
    assert job.remote is False
    assert job.status == "new"
    assert job.relevance_score == 0.0
    assert job.salary_currency == "USD"
    assert job.source_id == ""
    assert job.company_profile is None
    assert job.keywords == []
    assert job.required_skills == []
    assert job.created is not None
    assert job.updated is not None


def test_jobsearchquery_field_defaults():
    query = JobSearchQueryFactory()
    assert query.remote_only is False
    assert query.location == ""
    assert query.min_salary is None
    assert query.max_salary is None
    assert query.job_level == ""
    assert query.employment_type == ""
    assert query.last_executed is None


def test_feedsource_field_defaults():
    source = FeedSourceFactory()
    assert source.source_type == "rss"
    assert source.is_active is True
    assert source.last_fetched is None
    assert source.fetch_interval_minutes == 60
    assert source.config == {}


def test_feeditem_field_defaults():
    item = FeedItemFactory()
    assert item.raw_data == {}
    assert item.is_processed is False
    assert item.job is None


# ---------------------------------------------------------------------------
# unique_together constraints
# ---------------------------------------------------------------------------


def test_job_unique_together_source_source_id_user():
    user = UserFactory()
    JobFactory(source=JobSource.LINKEDIN, source_id="dup-1", user=user)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            JobFactory(source=JobSource.LINKEDIN, source_id="dup-1", user=user)


def test_job_same_source_id_different_user_allowed():
    user = UserFactory()
    other_user = UserFactory()
    JobFactory(source=JobSource.LINKEDIN, source_id="shared", user=user)
    JobFactory(source=JobSource.LINKEDIN, source_id="shared", user=other_user)
    assert (
        Job.objects.filter(source=JobSource.LINKEDIN, source_id="shared").count() == 2
    )


def test_job_same_user_different_source_id_allowed():
    user = UserFactory()
    JobFactory(source=JobSource.LINKEDIN, source_id="a", user=user)
    JobFactory(source=JobSource.LINKEDIN, source_id="b", user=user)
    assert Job.objects.filter(source=JobSource.LINKEDIN, user=user).count() == 2


def test_feeditem_unique_together_source_guid():
    source = FeedSourceFactory()
    FeedItemFactory(source=source, guid="dup-guid")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            FeedItemFactory(source=source, guid="dup-guid")


def test_feeditem_same_guid_different_source_allowed():
    source_a = FeedSourceFactory()
    source_b = FeedSourceFactory()
    FeedItemFactory(source=source_a, guid="shared-guid")
    FeedItemFactory(source=source_b, guid="shared-guid")
    assert FeedItem.objects.filter(guid="shared-guid").count() == 2


# ---------------------------------------------------------------------------
# __str__ behaviour
# ---------------------------------------------------------------------------


def test_feedsource_str():
    source = FeedSourceFactory(name="HN", source_type="hackernews")
    assert str(source) == "HN (Hacker News Who Is Hiring)"


def test_feeditem_str_uses_raw_data_title():
    source = FeedSourceFactory(name="MyFeed")
    item = FeedItemFactory(
        source=source, guid="g1", raw_data={"title": "Senior Engineer"}
    )
    assert str(item) == "Senior Engineer (MyFeed)"


def test_feeditem_str_falls_back_to_guid():
    source = FeedSourceFactory(name="MyFeed")
    item = FeedItemFactory(source=source, guid="g2", raw_data={})
    assert str(item) == "g2 (MyFeed)"


def test_feeditem_str_handles_non_dict_raw_data():
    source = FeedSourceFactory(name="MyFeed")
    item = FeedItemFactory(source=source, guid="g3", raw_data=["not", "a", "dict"])
    assert str(item) == "g3 (MyFeed)"


def test_feedfetchlog_str_reports_status():
    success = FeedFetchLogFactory(success=True)
    assert "Success" in str(success)
    assert success.source.name in str(success)

    failed = FeedFetchLogFactory(success=False)
    assert "Failed" in str(failed)


# ---------------------------------------------------------------------------
# JobSearchQuery.execute (controller mocked; the data-layer logic is real)
# ---------------------------------------------------------------------------


def test_jobsearchquery_execute_calls_controller_and_updates_timestamp(monkeypatch):
    results = [MagicMock(name="job-1"), MagicMock(name="job-2")]
    controller = MagicMock()
    controller.search.return_value = results
    controller_cls = MagicMock(return_value=controller)

    # models.JobSearchQuery.execute does a local "from jobboards.controllers
    # import JobBoardController". The bare "jobboards" package does not exist
    # on sys.path (the app is fartemis.jobboards), so inject a stub controller
    # for the duration of the test.
    fake_controllers = ModuleType("jobboards.controllers")
    fake_controllers.JobBoardController = controller_cls
    fake_pkg = ModuleType("jobboards")
    fake_pkg.controllers = fake_controllers
    monkeypatch.setitem(sys.modules, "jobboards", fake_pkg)
    monkeypatch.setitem(sys.modules, "jobboards.controllers", fake_controllers)

    query = JobSearchQueryFactory(
        query="python developer",
        location="Remote",
        remote_only=True,
        min_salary=100000,
        max_salary=200000,
        job_level="senior",
        employment_type="full_time",
    )
    assert query.last_executed is None

    returned = query.execute()

    assert returned == results
    controller_cls.assert_called_once_with()
    controller.search.assert_called_once_with(
        query="python developer",
        location="Remote",
        remote_only=True,
        min_salary=100000,
        max_salary=200000,
        job_level="senior",
        employment_type="full_time",
    )
    query.refresh_from_db()
    assert query.last_executed is not None
