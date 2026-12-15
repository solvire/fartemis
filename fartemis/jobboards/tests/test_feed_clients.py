"""Functional tests for the feed reader clients.

Covers ``fartemis/jobboards/feed_clients.py``: RSS/Atom, Hacker News
"Who is Hiring", Reddit, the standardised ``BaseFeedItem`` and the
``FeedAggregator``. ``feedparser`` and ``requests`` are mocked; no test hits
the network. Assertions are on the parsed ``BaseFeedItem`` shapes.
"""

from datetime import datetime
from unittest.mock import patch

import requests

from fartemis.jobboards import feed_clients
from fartemis.jobboards.feed_clients import BaseFeedItem
from fartemis.jobboards.feed_clients import FeedAggregator
from fartemis.jobboards.feed_clients import HackerNewsWhoIsHiringClient
from fartemis.jobboards.feed_clients import RedditJobBoardClient
from fartemis.jobboards.feed_clients import RSSFeedClient


class FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data


class FakeEntry:
    """Attribute-accessible feed entry, like a feedparser entry."""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeTag:
    def __init__(self, term):
        self.term = term


class FakeFeed:
    def __init__(self, entries, *, bozo=False, bozo_exception=None):
        self.entries = entries
        self.bozo = bozo
        self.bozo_exception = bozo_exception


# ---------------------------------------------------------------------------
# BaseFeedItem
# ---------------------------------------------------------------------------


def test_base_feed_item_generates_stable_guid():
    import hashlib

    item = BaseFeedItem(
        title="Engineer",
        description="desc",
        url="https://example.com/job/1",
        source_name="example",
    )
    expected = hashlib.md5(  # noqa: S324
        b"https://example.com/job/1|Engineer|example",
    ).hexdigest()
    assert item.original_guid == expected


def test_base_feed_item_keeps_supplied_guid():
    item = BaseFeedItem(
        title="Engineer",
        description="desc",
        url="https://example.com/job/1",
        source_name="example",
        original_guid="supplied-guid",
    )
    assert item.original_guid == "supplied-guid"


def test_base_feed_item_to_dict_serialises_fields():
    item = BaseFeedItem(
        title="Engineer",
        description="desc",
        url="https://example.com/job/1",
        company_name="Acme",
        location="Remote",
        posted_date=datetime(2024, 1, 2, 3, 4, 5),  # noqa: DTZ001
        source_name="example",
        original_guid="g1",
        original_data={"raw": True},
    )
    assert item.to_dict() == {
        "title": "Engineer",
        "description": "desc",
        "url": "https://example.com/job/1",
        "company_name": "Acme",
        "location": "Remote",
        "posted_date": "2024-01-02T03:04:05",
        "source_name": "example",
        "guid": "g1",
        "original_data": {"raw": True},
    }


def test_base_feed_item_to_dict_handles_missing_date():
    item = BaseFeedItem(
        title="Engineer",
        description="desc",
        url="https://example.com/job/1",
        source_name="example",
    )
    assert item.to_dict()["posted_date"] is None
    assert item.to_dict()["original_data"] == {}


# ---------------------------------------------------------------------------
# RSSFeedClient
# ---------------------------------------------------------------------------


def _good_entry():
    return FakeEntry(
        title="Senior Python Engineer",
        description="<p>Great <b>role</b></p>",
        link="https://example.com/jobs/1",
        id="guid-1",
        published_parsed=(2024, 1, 2, 3, 4, 5, 0, 0, 0),
        author="Acme Corp",
        tags=[FakeTag("Remote")],
    )


def test_rss_feed_client_parses_entry():
    client = RSSFeedClient("My Feed", "https://example.com/feed.xml")
    with patch.object(
        feed_clients.feedparser, "parse", return_value=FakeFeed([_good_entry()]),
    ):
        jobs = client.fetch_jobs()

    assert len(jobs) == 1
    job = jobs[0]
    assert isinstance(job, BaseFeedItem)
    assert job.title == "Senior Python Engineer"
    assert job.description == "Great role"
    assert job.url == "https://example.com/jobs/1"
    assert job.company_name == "Acme Corp"
    assert job.location == "Remote"
    assert job.posted_date == datetime(2024, 1, 2, 3, 4, 5)  # noqa: DTZ001
    assert job.source_name == "My Feed"
    assert job.original_guid == "guid-1"


def test_rss_feed_client_extracts_company_from_tag():
    entry = _good_entry()
    entry.tags = [FakeTag("company: Globex")]
    client = RSSFeedClient("My Feed", "https://example.com/feed.xml")
    with patch.object(feed_clients.feedparser, "parse", return_value=FakeFeed([entry])):
        jobs = client.fetch_jobs()
    assert jobs[0].company_name == "company: Globex"
    assert jobs[0].location is None


def test_rss_feed_client_skips_entry_that_fails_processing():
    bad = FakeEntry(
        title="Bad",
        description="x",
        link="https://example.com/jobs/bad",
        id="bad",
        published_parsed=(2024, 13, 1, 0, 0, 0, 0, 0, 0),
    )
    client = RSSFeedClient("My Feed", "https://example.com/feed.xml")
    with patch.object(
        feed_clients.feedparser, "parse", return_value=FakeFeed([bad, _good_entry()]),
    ):
        jobs = client.fetch_jobs()
    assert len(jobs) == 1
    assert jobs[0].title == "Senior Python Engineer"


def test_rss_feed_client_tolerates_bozo_feed():
    feed = FakeFeed([_good_entry()], bozo=True, bozo_exception=Exception("boom"))
    client = RSSFeedClient("My Feed", "https://example.com/feed.xml")
    with patch.object(feed_clients.feedparser, "parse", return_value=feed):
        jobs = client.fetch_jobs()
    assert len(jobs) == 1


def test_rss_feed_client_returns_empty_on_parse_failure():
    client = RSSFeedClient("My Feed", "https://example.com/feed.xml")
    with patch.object(
        feed_clients.feedparser, "parse", side_effect=Exception("network down"),
    ):
        assert client.fetch_jobs() == []


# ---------------------------------------------------------------------------
# HackerNewsWhoIsHiringClient
# ---------------------------------------------------------------------------


def test_hn_init_builds_thread_url():
    client = HackerNewsWhoIsHiringClient(thread_id="123")
    assert client.thread_id == "123"
    assert client.url == "https://news.ycombinator.com/item?id=123"


def test_hn_find_latest_thread_id():
    responses = {
        "https://hacker-news.firebaseio.com/v0/topstories.json": [111, 222],
        "https://hacker-news.firebaseio.com/v0/item/111.json": {"title": "Unrelated"},
        "https://hacker-news.firebaseio.com/v0/item/222.json": {
            "title": "Ask HN: Who is hiring? (Dec 2026)",
        },
    }

    def fake_get(url, **kwargs):
        return FakeResponse(200, responses[url])

    client = HackerNewsWhoIsHiringClient()
    with patch.object(feed_clients.requests, "get", side_effect=fake_get):
        assert client._find_latest_thread_id() == "222"  # noqa: SLF001


def test_hn_fetch_jobs_parses_comments():
    thread = {"kids": [1, 2]}
    comment_1 = {
        "text": (
            "Acme Corp | Remote | Backend Engineer | "
            "https://acme.example.com/jobs/1"
        ),
        "time": 1700000000,
    }
    comment_2 = {"text": "removed", "deleted": True}

    def fake_get(url, **kwargs):
        if url.endswith("/999.json"):
            return FakeResponse(200, thread)
        if url.endswith("/1.json"):
            return FakeResponse(200, comment_1)
        return FakeResponse(200, comment_2)

    client = HackerNewsWhoIsHiringClient(thread_id="999")
    with patch.object(feed_clients.requests, "get", side_effect=fake_get):
        jobs = client.fetch_jobs()

    assert len(jobs) == 1
    job = jobs[0]
    assert job.company_name == "Acme Corp"
    assert job.location == "Remote"
    assert job.title == "Backend Engineer"
    assert job.url == "https://acme.example.com/jobs/1"
    assert job.posted_date == datetime.fromtimestamp(1700000000)  # noqa: DTZ006
    assert job.source_name == "hackernews_hiring"
    assert job.original_guid == "hn-1"


def test_hn_fetch_jobs_falls_back_to_comment_url():
    thread = {"kids": [7]}
    comment = {"text": "Gamma | NYC | Platform Engineer", "time": 1700000001}

    def fake_get(url, **kwargs):
        if url.endswith("/999.json"):
            return FakeResponse(200, thread)
        return FakeResponse(200, comment)

    client = HackerNewsWhoIsHiringClient(thread_id="999")
    with patch.object(feed_clients.requests, "get", side_effect=fake_get):
        jobs = client.fetch_jobs()

    assert jobs[0].url == "https://news.ycombinator.com/item?id=7"
    assert jobs[0].title == "Platform Engineer"


def test_hn_fetch_jobs_invalid_thread_returns_empty():
    client = HackerNewsWhoIsHiringClient(thread_id="999")
    with patch.object(
        feed_clients.requests, "get", return_value=FakeResponse(200, {"id": 999}),
    ):
        assert client.fetch_jobs() == []


def test_hn_fetch_jobs_no_thread_id_returns_empty():
    client = HackerNewsWhoIsHiringClient()
    with patch.object(client, "_find_latest_thread_id", return_value=None):
        assert client.fetch_jobs() == []


def test_hn_find_latest_thread_id_transport_error_returns_none():
    client = HackerNewsWhoIsHiringClient()
    with patch.object(
        feed_clients.requests, "get", side_effect=requests.exceptions.ConnectionError(),
    ):
        assert client._find_latest_thread_id() is None  # noqa: SLF001


# ---------------------------------------------------------------------------
# RedditJobBoardClient
# ---------------------------------------------------------------------------


def test_reddit_init_builds_url():
    client = RedditJobBoardClient("reddit_jobs", "jobbit")
    assert client.url == "https://www.reddit.com/r/jobbit/new.json?sort=new"


def test_reddit_fetch_jobs_parses_and_filters():
    payload = {
        "data": {
            "children": [
                {
                    "data": {
                        "title": "[Hiring] Backend Engineer at Acme Corp | Remote",
                        "selftext": "We are hiring now.",
                        "permalink": "/r/jobbit/comments/abc/backend/",
                        "created_utc": 1700000000,
                        "id": "abc",
                    },
                },
                {
                    "data": {
                        "title": "Weekly discussion thread",
                        "selftext": "chat",
                        "permalink": "/r/jobbit/comments/def/chat/",
                        "created_utc": 1700000001,
                        "id": "def",
                    },
                },
            ],
        },
    }
    client = RedditJobBoardClient("reddit_jobs", "jobbit")
    with patch.object(
        feed_clients.requests, "get", return_value=FakeResponse(200, payload),
    ):
        jobs = client.fetch_jobs()

    assert len(jobs) == 1
    job = jobs[0]
    assert job.title == "[Hiring] Backend Engineer at Acme Corp | Remote"
    assert job.description == "We are hiring now."
    assert job.url == "https://www.reddit.com/r/jobbit/comments/abc/backend/"
    assert job.posted_date == datetime.fromtimestamp(1700000000)  # noqa: DTZ006
    assert job.source_name == "reddit_jobbit"
    assert job.original_guid == "abc"
    assert job.company_name == "acme corp"
    assert job.location == "remote"


def test_reddit_fetch_jobs_invalid_format_returns_empty():
    client = RedditJobBoardClient("reddit_jobs", "jobbit")
    with patch.object(
        feed_clients.requests, "get", return_value=FakeResponse(200, {"data": {}}),
    ):
        assert client.fetch_jobs() == []


def test_reddit_fetch_jobs_transport_error_returns_empty():
    client = RedditJobBoardClient("reddit_jobs", "jobbit")
    with patch.object(
        feed_clients.requests, "get", side_effect=requests.exceptions.Timeout(),
    ):
        assert client.fetch_jobs() == []


# ---------------------------------------------------------------------------
# FeedAggregator
# ---------------------------------------------------------------------------


class _StubClient:
    name = "stub"

    def __init__(self, name, jobs=None, error=None):
        self.name = name
        self._jobs = jobs or []
        self._error = error

    def fetch_jobs(self, **kwargs):
        if self._error is not None:
            raise self._error
        return self._jobs


def _item(title):
    return BaseFeedItem(
        title=title,
        description="d",
        url=f"https://example.com/{title}",
        source_name="stub",
    )


def test_feed_aggregator_combines_sources():
    aggregator = FeedAggregator()
    aggregator.add_client(_StubClient("a", jobs=[_item("one")]))
    aggregator.add_client(_StubClient("b", jobs=[_item("two"), _item("three")]))
    assert len(aggregator.fetch_all_jobs()) == 3  # noqa: PLR2004


def test_feed_aggregator_skips_failing_client():
    aggregator = FeedAggregator()
    aggregator.add_client(_StubClient("bad", error=RuntimeError("boom")))
    aggregator.add_client(_StubClient("good", jobs=[_item("ok")]))
    jobs = aggregator.fetch_all_jobs()
    assert len(jobs) == 1
    assert jobs[0].title == "ok"
