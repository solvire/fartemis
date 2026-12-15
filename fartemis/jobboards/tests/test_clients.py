"""Functional tests for the external job-board clients.

Covers ``fartemis/jobboards/clients.py`` and ``fartemis/jobboards/exceptions.py``.

The HTTP transport (``requests``) is mocked everywhere; no test hits the
network. Tests assert on the parsed/standardised dicts the clients return, not
merely that a call happened.
"""

import sys
from pathlib import Path
from unittest.mock import patch

# Bootstrap: ``fartemis/jobboards/clients.py`` imports ``jobboards.constants``
# (a bare top-level import), which only resolves because ``manage.py`` appends
# the inner ``fartemis/`` directory to ``sys.path``. pytest does not, so mirror
# that here rather than modify application code.
_APPS_DIR = Path(__file__).resolve().parents[2]
if str(_APPS_DIR) not in sys.path:
    sys.path.insert(0, str(_APPS_DIR))

import pytest  # noqa: E402
import requests  # noqa: E402
from rest_framework.exceptions import NotFound  # noqa: E402

from fartemis.jobboards.clients import BaseAPIClient  # noqa: E402
from fartemis.jobboards.clients import JobBoardClientFactory  # noqa: E402
from fartemis.jobboards.clients import LinkedInClient  # noqa: E402
from fartemis.jobboards.clients import ZyteClient  # noqa: E402
from fartemis.jobboards.constants import JobSource  # noqa: E402
from fartemis.jobboards.exceptions import ClientInitializationException  # noqa: E402

DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Content-Accept": "application/json",
    "User-Agent": "Fartemis/1.0",
}


class FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:  # noqa: PLR2004
            message = f"HTTP {self.status_code} for url"
            raise requests.exceptions.HTTPError(message)


@pytest.fixture(autouse=True)
def _reset_shared_headers():
    """``BaseAPIClient.headers`` is a class attribute; keep tests isolated."""
    BaseAPIClient.headers = dict(DEFAULT_HEADERS)
    yield
    BaseAPIClient.headers = dict(DEFAULT_HEADERS)


# ---------------------------------------------------------------------------
# exceptions.py
# ---------------------------------------------------------------------------


def test_client_initialization_exception_is_drf_not_found():
    assert issubclass(ClientInitializationException, NotFound)


# ---------------------------------------------------------------------------
# LinkedInClient
# ---------------------------------------------------------------------------


def test_linkedin_set_authentication_sets_token_and_headers():
    client = LinkedInClient()
    client.set_authentication(api_key="secret-key", base_url="https://example.test/v2")

    assert client.auth_token == "secret-key"  # noqa: S105
    assert client.base_url == "https://example.test/v2"
    assert client.headers["Authorization"] == "Bearer secret-key"
    assert client.headers["X-Restli-Protocol-Version"] == "2.0.0"


def test_linkedin_set_authentication_requires_api_key():
    client = LinkedInClient()
    with pytest.raises(ValueError, match="api_key is required"):
        client.set_authentication()


def test_linkedin_init_with_api_key_authenticates():
    client = LinkedInClient(api_key="abc", base_url="https://api.test/v2")
    assert client.auth_token == "abc"  # noqa: S105
    assert client.base_url == "https://api.test/v2"
    assert client.headers["Authorization"] == "Bearer abc"


def test_linkedin_check_credentials_mock_short_circuits():
    client = LinkedInClient(use_mock_data=True)
    assert client.check_credentials() == {"status": "mock_authenticated"}


def test_linkedin_check_credentials_success_returns_json():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(
            200, {"localizedFirstName": "Ada"},
        )
        result = client.check_credentials()

    assert result == {"localizedFirstName": "Ada"}
    requests_mock.get.assert_called_once_with(
        "https://api.linkedin.com/v2/me", headers=client.headers,
    )


def test_linkedin_check_credentials_non_200_returns_none():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(401, text="unauthorized")
        assert client.check_credentials() is None


def test_linkedin_check_credentials_transport_error_returns_none():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.side_effect = requests.exceptions.ConnectionError("down")
        assert client.check_credentials() is None


LINKEDIN_JOB_ELEMENT = {
    "id": "4001",
    "title": "Senior Python Engineer",
    "companyName": "Acme Corp",
    "location": "Remote, US",
    "workplaceType": "Remote",
    "description": "Build things",
    "descriptionHtml": "<p>Build things</p>",
    "listedAt": 1700000000,
}


def test_linkedin_search_jobs_parses_elements():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(
            200, {"elements": [LINKEDIN_JOB_ELEMENT]},
        )
        results = client.search_jobs(
            "python", "Raleigh, NC", remote=True, job_level="4,5",
        )

    assert results == [
        {
            "id": "4001",
            "title": "Senior Python Engineer",
            "company": "Acme Corp",
            "location": "Remote, US",
            "remote": True,
            "description": "Build things",
            "description_html": "<p>Build things</p>",
            "url": "https://www.linkedin.com/jobs/view/4001",
            "posted_date": 1700000000,
        },
    ]

    _, call_kwargs = requests_mock.get.call_args
    params = call_kwargs["params"]
    assert params["keywords"] == "python"
    assert params["location"] == "Raleigh, NC"
    assert params["remoteFilter"] == "true"
    assert params["experienceLevels"] == "4,5"


def test_linkedin_search_jobs_empty_elements():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(200, {})
        assert client.search_jobs("python") == []


def test_linkedin_search_jobs_transport_error_returns_empty():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.side_effect = requests.exceptions.Timeout("timeout")
        assert client.search_jobs("python") == []


def test_linkedin_search_jobs_mock_data_shape():
    client = LinkedInClient(use_mock_data=True)
    results = client.search_jobs("python", "Austin, TX")
    assert len(results) == 3  # noqa: PLR2004
    assert results[0]["title"] == "Python Developer"
    assert results[0]["location"] == "Austin, TX"
    assert results[0]["url"].startswith("https://www.linkedin.com/jobs/view/")


def test_linkedin_get_job_details_parses_payload():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(200, LINKEDIN_JOB_ELEMENT)
        details = client.get_job_details("4001")

    assert details["id"] == "4001"
    assert details["title"] == "Senior Python Engineer"
    assert details["remote"] is True
    assert details["url"] == "https://www.linkedin.com/jobs/view/4001"


def test_linkedin_get_job_details_transport_error_returns_empty_dict():
    client = LinkedInClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.get.return_value = FakeResponse(500, text="boom")
        assert client.get_job_details("4001") == {}


def test_linkedin_extract_job_id_from_entity_urn():
    client = LinkedInClient()
    details = client._extract_job_details(  # noqa: SLF001
        {"entityUrn": "urn:li:jobPosting:98765", "title": "X"},
    )
    assert details["id"] == "98765"
    assert details["url"] == "https://www.linkedin.com/jobs/view/98765"


def test_linkedin_extract_job_uses_nested_job_view():
    client = LinkedInClient()
    details = client._extract_job_details(  # noqa: SLF001
        {
            "id": "1",
            "jobView": {
                "title": "Nested Title",
                "companyName": "Nested Co",
                "workplaceType": "On-site",
            },
        },
    )
    assert details["title"] == "Nested Title"
    assert details["company"] == "Nested Co"
    assert details["remote"] is False


def test_linkedin_get_job_details_mock_shape():
    client = LinkedInClient(use_mock_data=True)
    details = client.get_job_details("777")
    assert details["id"] == "777"
    assert details["url"] == "https://www.linkedin.com/jobs/view/777"


# ---------------------------------------------------------------------------
# ZyteClient
# ---------------------------------------------------------------------------


def test_zyte_set_authentication_sets_basic_auth():
    client = ZyteClient()
    client.set_authentication(api_key="zyte-key", base_url="https://z.test/v1")
    assert client.api_key == "zyte-key"
    assert client.auth == ("zyte-key", "")
    assert client.base_url == "https://z.test/v1"


def test_zyte_set_authentication_requires_api_key():
    client = ZyteClient()
    with pytest.raises(ValueError, match="api_key is required"):
        client.set_authentication()


def test_zyte_check_credentials_mock_short_circuits():
    client = ZyteClient(use_mock_data=True)
    assert client.check_credentials() == {"status": "mock_authenticated"}


def test_zyte_check_credentials_success():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.return_value = FakeResponse(200, {"browserHtml": ""})
        assert client.check_credentials() == {"status": "authenticated"}

    _, call_kwargs = requests_mock.post.call_args
    assert call_kwargs["auth"] == ("k", "")
    assert call_kwargs["json"]["httpResponseBody"] is True


def test_zyte_check_credentials_non_200_returns_none():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.return_value = FakeResponse(403, text="forbidden")
        assert client.check_credentials() is None


def test_zyte_check_credentials_transport_error_returns_none():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.side_effect = requests.exceptions.ConnectionError()
        assert client.check_credentials() is None


@pytest.mark.xfail(
    reason=(
        "BUG clients.py:391 - ZyteClient.search_jobs calls "
        "self._extract_job_details, which is only defined on LinkedInClient, "
        "so it raises AttributeError and the except swallows it into []."
    ),
    strict=True,
)
def test_zyte_search_jobs_parses_job_postings():
    client = ZyteClient(api_key="k")
    payload = {
        "jobPosting": {
            "results": [
                {
                    "id": "9001",
                    "title": "Data Engineer",
                    "companyName": "Globex",
                    "location": "Hybrid - NYC",
                    "workplaceType": "Hybrid",
                },
            ],
        },
    }
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.return_value = FakeResponse(200, payload)
        results = client.search_jobs("data engineer", "NYC")

    assert len(results) == 1
    assert results[0]["id"] == "9001"
    assert results[0]["company"] == "Globex"
    assert results[0]["remote"] is False


def test_zyte_search_jobs_transport_error_returns_empty():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.return_value = FakeResponse(500, text="boom")
        assert client.search_jobs("data engineer") == []


@pytest.mark.xfail(
    reason=(
        "BUG clients.py:497 - find_linkedin_profile builds its result with "
        "JobSource.ZYTE, but constants.JobSource has no ZYTE attribute, so it "
        "raises AttributeError and returns {}."
    ),
    strict=True,
)
def test_zyte_find_linkedin_profile_parses_two_step_flow():
    client = ZyteClient(api_key="k")
    search_html = {
        "browserHtml": (
            '<a href="https://www.linkedin.com/in/jane-doe">profile</a>'
        ),
    }
    profile_html = {
        "browserHtml": (
            "<title>Jane Doe | LinkedIn</title>"
            '<h2 class="profile mt1">Staff Engineer</h2>'
        ),
    }
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.side_effect = [
            FakeResponse(200, search_html),
            FakeResponse(200, profile_html),
        ]
        result = client.find_linkedin_profile("Jane", "Doe", "Acme")

    assert result["url"] == "https://www.linkedin.com/in/jane-doe"
    assert result["handle"] == "jane-doe"
    assert result["name"] == "Jane Doe"
    assert result["title"] == "Staff Engineer"
    assert result["source"] == JobSource.ZYTE


def test_zyte_find_linkedin_profile_no_urls_returns_empty():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.return_value = FakeResponse(
            200, {"browserHtml": "<p>no profiles here</p>"},
        )
        assert client.find_linkedin_profile("Nobody", "Here") == {}


def test_zyte_find_linkedin_profile_transport_error_returns_empty():
    client = ZyteClient(api_key="k")
    with patch("fartemis.jobboards.clients.requests") as requests_mock:
        requests_mock.post.side_effect = requests.exceptions.ConnectionError()
        assert client.find_linkedin_profile("Jane", "Doe") == {}


@pytest.mark.xfail(
    reason=(
        "BUG clients.py:560 - _get_mock_linkedin_profile tags the result with "
        "JobSource.ZYTE, which does not exist, so the mock path also raises."
    ),
    strict=True,
)
def test_zyte_find_linkedin_profile_mock_shape():
    client = ZyteClient(use_mock_data=True)
    result = client.find_linkedin_profile("Ada", "Lovelace", "Analytical Engines")
    assert result["handle"] == "adalovelace"
    assert result["name"] == "Ada Lovelace"
    assert result["company"] == "Analytical Engines"
    assert result["source"] == JobSource.ZYTE


# ---------------------------------------------------------------------------
# JobBoardClientFactory
# ---------------------------------------------------------------------------


def test_factory_creates_linkedin_client(settings):
    settings.LINKEDIN_CLIENT_KEY = "linkedin-key"
    settings.MOCK_DATA = True
    client = JobBoardClientFactory.create("linkedin")
    assert isinstance(client, LinkedInClient)
    assert client.api_key == "linkedin-key"
    assert client.use_mock_data is True


def test_factory_creates_zyte_client(settings):
    settings.ZYTE_API_KEY = "zyte-key"
    settings.MOCK_DATA = True
    client = JobBoardClientFactory.create("zyte")
    assert isinstance(client, ZyteClient)
    assert client.api_key == "zyte-key"
    assert client.use_mock_data is True


def test_factory_unknown_client_raises_value_error():
    with pytest.raises(ValueError, match="No client implementation"):
        JobBoardClientFactory.create("monster")
