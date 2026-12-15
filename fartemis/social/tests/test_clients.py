"""Functional tests for the social API clients.

``fartemis/social/clients.py`` imports the Bluesky (``atproto``) and GitHub
(``PyGithub``) SDKs at module import time. Those SDKs are the external
transports; every test patches the SDK classes, so no network call is made.
If the SDK is not installed the whole module is skipped (with the reason),
rather than the client module being altered.
"""

from datetime import datetime
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest
from github import GithubException

from fartemis.social.constants import Social

pytestmark = pytest.mark.django_db

try:
    from fartemis.social import exceptions as social_exceptions
    from fartemis.social.clients import APIClientFactory
    from fartemis.social.clients import BlueskyClient
    from fartemis.social.clients import GitHubClient
except ImportError as exc:  # pragma: no cover - environment guard
    pytest.skip(
        f"social.clients cannot be imported (external SDK missing): {exc}",
        allow_module_level=True,
    )


def _authenticated_bluesky():
    client = BlueskyClient()
    client.set_authentication(
        username="ada.bsky.social",
        password="app-password",
        base_url="https://bsky.social",
    )
    return client


# BlueskyClient: auth setup ----------------------------------------------------


def test_bluesky_set_authentication_requires_base_url():
    client = BlueskyClient()
    with pytest.raises(social_exceptions.ClientInitializationException):
        client.set_authentication(username="ada.bsky.social", password="pw")


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_set_authentication_stores_credentials(mock_bluesky):
    client = _authenticated_bluesky()
    assert client.username == "ada.bsky.social"
    assert client.password == "app-password"
    assert client.base_url == "https://bsky.social"
    assert client.client is mock_bluesky.return_value
    mock_bluesky.assert_called_once_with()


# BlueskyClient: authenticate + check_credentials ------------------------------


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_authenticate_returns_profile_and_sets_did(mock_bluesky):
    client = _authenticated_bluesky()
    profile = client.authenticate()
    assert profile is mock_bluesky.return_value.login.return_value
    assert client.did == mock_bluesky.return_value.me.did
    mock_bluesky.return_value.login.assert_called_once_with("ada.bsky.social", "app-password")


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_authenticate_returns_none_on_failure(mock_bluesky):
    mock_bluesky.return_value.login.side_effect = Exception("bad credentials")
    client = _authenticated_bluesky()
    assert client.authenticate() is None


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_check_credentials_returns_current_profile(mock_bluesky):
    client = _authenticated_bluesky()
    profile = client.check_credentials()
    assert profile is mock_bluesky.return_value.app.bsky.actor.get_profile.return_value
    mock_bluesky.return_value.app.bsky.actor.get_profile.assert_called_once_with(
        mock_bluesky.return_value.me.did
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_check_credentials_falls_back_to_authenticate_on_error(mock_bluesky):
    client = _authenticated_bluesky()
    mock_bluesky.return_value.app.bsky.actor.get_profile.side_effect = Exception("expired")
    result = client.check_credentials()
    assert result is mock_bluesky.return_value.login.return_value


# BlueskyClient: request building / response parsing ---------------------------


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_get_profile_passes_actor(mock_bluesky):
    client = _authenticated_bluesky()
    profile = client.get_profile("other.bsky.social")
    assert profile is mock_bluesky.return_value.app.bsky.actor.get_profile.return_value
    mock_bluesky.return_value.app.bsky.actor.get_profile.assert_called_once_with(
        "other.bsky.social"
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_get_profile_unauthenticated_returns_none(mock_bluesky):
    mock_bluesky.return_value.login.side_effect = Exception("nope")
    client = _authenticated_bluesky()
    client.client.me = None
    assert client.get_profile("other.bsky.social") is None


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_create_post_sends_text_and_returns_response(mock_bluesky):
    client = _authenticated_bluesky()
    response = client.create_post("Hello world")
    assert response is mock_bluesky.return_value.send_post.return_value
    mock_bluesky.return_value.send_post.assert_called_once_with(
        text="Hello world", reply_to=None, embed=None
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_create_post_forwards_reply_and_media(mock_bluesky):
    client = _authenticated_bluesky()
    reply = {"root": "x"}
    media = ["img"]
    client.create_post("Hi", reply_to=reply, media=media)
    mock_bluesky.return_value.send_post.assert_called_once_with(
        text="Hi", reply_to=reply, embed=media
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_create_post_returns_none_when_not_initialized(mock_bluesky):
    client = BlueskyClient()
    assert client.create_post("Hi") is None


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_get_timeline_passes_paging_args(mock_bluesky):
    client = _authenticated_bluesky()
    timeline = client.get_timeline(algorithm="hot", cursor="c1", limit=10)
    assert timeline is mock_bluesky.return_value.get_timeline.return_value
    mock_bluesky.return_value.get_timeline.assert_called_once_with(
        algorithm="hot", cursor="c1", limit=10
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_get_user_posts_passes_filter(mock_bluesky):
    client = _authenticated_bluesky()
    feed = client.get_user_posts("ada.bsky.social", cursor="c2", limit=5, filter="posts_no_replies")
    assert feed is mock_bluesky.return_value.get_author_feed.return_value
    mock_bluesky.return_value.get_author_feed.assert_called_once_with(
        actor="ada.bsky.social", cursor="c2", limit=5, filter="posts_no_replies"
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_follow_and_unfollow(mock_bluesky):
    client = _authenticated_bluesky()
    client.follow_user("other.bsky.social")
    client.unfollow_user("other.bsky.social")
    mock_bluesky.return_value.follow.assert_called_once_with("other.bsky.social")
    mock_bluesky.return_value.delete_follow.assert_called_once_with("other.bsky.social")


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_like_and_unlike(mock_bluesky):
    client = _authenticated_bluesky()
    client.like_post("at://uri", "cid")
    client.unlike_post("at://uri")
    mock_bluesky.return_value.like.assert_called_once_with("at://uri", "cid")
    mock_bluesky.return_value.delete_like.assert_called_once_with("at://uri")


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_search_posts_and_users(mock_bluesky):
    client = _authenticated_bluesky()
    client.search_posts("python jobs")
    client.search_users("ada")
    mock_bluesky.return_value.search_posts.assert_called_once_with(
        query="python jobs", cursor=None, limit=None
    )
    mock_bluesky.return_value.search_actors.assert_called_once_with(
        query="ada", cursor=None, limit=None
    )


@patch("fartemis.social.clients.Bluesky")
def test_bluesky_get_notifications_passes_seen_at(mock_bluesky):
    client = _authenticated_bluesky()
    client.get_notifications(cursor="c", limit=20, seen_at="2024-01-01T00:00:00Z")
    mock_bluesky.return_value.get_notifications.assert_called_once_with(
        cursor="c", limit=20, seen_at="2024-01-01T00:00:00Z"
    )


# GitHubClient -----------------------------------------------------------------


@patch("fartemis.social.clients.Github")
def test_github_set_authentication_creates_client(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token", base_url="https://api.github.com")
    assert client.token == "token"
    assert client.github is mock_github.return_value
    mock_github.assert_called_once_with("token")


@patch("fartemis.social.clients.Github")
def test_github_check_credentials_returns_login(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    user = mock_github.return_value.get_user.return_value
    user.login = "ada"
    user.name = "Ada Lovelace"
    assert client.check_credentials() == {"login": "ada", "name": "Ada Lovelace", "valid": True}


@patch("fartemis.social.clients.Github")
def test_github_check_credentials_without_client_returns_none(mock_github):
    assert GitHubClient().check_credentials() is None


@patch("fartemis.social.clients.Github")
def test_github_get_repository_commits_builds_filters(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    repo = mock_github.return_value.get_repo.return_value
    repo.get_commits.return_value = ["c1", "c2"]
    since = datetime(2024, 1, 1)
    until = datetime(2024, 2, 1)
    commits = client.get_repository_commits(
        "owner", "repo", since=since, until=until, branch="main"
    )
    mock_github.return_value.get_repo.assert_called_once_with("owner/repo")
    repo.get_commits.assert_called_once_with(sha="main", since=since, until=until)
    assert commits == ["c1", "c2"]


@patch("fartemis.social.clients.Github")
def test_github_get_repository_commits_omits_unset_filters(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    repo = mock_github.return_value.get_repo.return_value
    repo.get_commits.return_value = []
    client.get_repository_commits("owner", "repo")
    repo.get_commits.assert_called_once_with()


@patch("fartemis.social.clients.Github")
def test_github_get_repository_commits_returns_empty_when_repo_missing(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    mock_github.return_value.get_repo.side_effect = GithubException(404, "not found", None)
    assert client.get_repository_commits("owner", "missing") == []


@patch("fartemis.social.clients.Github")
def test_github_get_commit_files_returns_files(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    commit = mock_github.return_value.get_repo.return_value.get_commit.return_value
    commit.files = ["f1", "f2"]
    assert client.get_commit_files("owner", "repo", "sha") == ["f1", "f2"]


@patch("fartemis.social.clients.Github")
def test_github_get_commit_stats_returns_dict(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    commit = mock_github.return_value.get_repo.return_value.get_commit.return_value
    commit.stats.additions = 10
    commit.stats.deletions = 2
    commit.stats.total = 12
    assert client.get_commit_stats("owner", "repo", "sha") == {
        "additions": 10,
        "deletions": 2,
        "total": 12,
    }


@patch("fartemis.social.clients.Github")
def test_github_get_latest_release_returns_first(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    repo = mock_github.return_value.get_repo.return_value
    releases = MagicMock()
    releases.totalCount = 2
    releases.__getitem__.return_value = "release-0"
    repo.get_releases.return_value = releases
    assert client.get_latest_release("owner", "repo") == "release-0"
    releases.__getitem__.assert_called_once_with(0)


@patch("fartemis.social.clients.Github")
def test_github_get_latest_release_none_when_empty(mock_github):
    client = GitHubClient()
    client.set_authentication(password="token")
    repo = mock_github.return_value.get_repo.return_value
    releases = MagicMock()
    releases.totalCount = 0
    repo.get_releases.return_value = releases
    assert client.get_latest_release("owner", "repo") is None


# APIClientFactory -------------------------------------------------------------


@patch("fartemis.social.clients.Bluesky")
def test_factory_generates_bluesky_client(mock_bluesky, settings):
    settings.BLUESKY_USERNAME = "ada.bsky.social"
    settings.BLUESKY_PASSWORD = "pw"
    settings.BLUESKY_BASE_URL = "https://bsky.social"
    client = APIClientFactory.generate(Social.BLUESKY)
    assert isinstance(client, BlueskyClient)
    assert client.username == "ada.bsky.social"
    assert client.client is mock_bluesky.return_value


@patch("fartemis.social.clients.Github")
def test_factory_generates_github_client(mock_github, settings):
    settings.GITHUB_ACCESS_TOKEN = "token"
    settings.GITHUB_BASE_URL = "https://api.github.com"
    client = APIClientFactory.generate(Social.GITHUB)
    assert isinstance(client, GitHubClient)
    assert client.token == "token"
    assert client.github is mock_github.return_value


def test_factory_unknown_client_raises():
    with pytest.raises(social_exceptions.ClientInitializationException):
        APIClientFactory.generate("does-not-exist")
