"""Functional tests for the social management commands.

Both ``github`` and ``github_content_generator`` import ``clients`` /
``controllers`` (which import the ``atproto`` SDK at module load), so the
module is skipped when that external SDK is absent. GitHub and LLM access
is mocked; no network call is made.
"""

import types
from datetime import datetime
from io import StringIO
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest
from django.core.management import CommandError
from django.core.management import call_command

pytestmark = pytest.mark.django_db

try:
    from fartemis.social.management.commands import github  # noqa: F401
    from fartemis.social.management.commands import (  # noqa: F401
        github_content_generator,
    )
    from fartemis.social.models import DocumentationEntry
    from fartemis.social.models import PublishContent
except ImportError as exc:  # pragma: no cover - environment guard
    pytest.skip(
        f"social management commands cannot be imported (external SDK missing): {exc}",
        allow_module_level=True,
    )


def _fake_commit(sha="a" * 40, message="Do a thing"):
    return types.SimpleNamespace(
        sha=sha,
        commit=types.SimpleNamespace(
            message=message,
            author=types.SimpleNamespace(
                name="Ada",
                email="ada@example.com",
                date=datetime(2024, 1, 1, 12, 0, 0),
            ),
        ),
        stats=types.SimpleNamespace(additions=3, deletions=1, total=4),
        files=[
            types.SimpleNamespace(
                filename="fartemis/a.py", status="modified", additions=3, deletions=1
            )
        ],
    )


def _summary():
    return {
        "title": "Fartemis Development Update: 1 New Commits",
        "body": "Body",
        "short_content": "short",
        "micro_content": "micro",
        "hashtags": ["Python"],
    }


# github command ---------------------------------------------------------------


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_authenticates_without_repo(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    mock_generate.return_value = client
    out = StringIO()
    call_command("github", stdout=out)
    output = out.getvalue()
    assert "Successfully authenticated as ada" in output
    assert "No repository specified" in output


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_raises_when_auth_fails(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = None
    mock_generate.return_value = client
    with pytest.raises(CommandError):
        call_command("github", stdout=StringIO())


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_reports_repository(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    repo = MagicMock()
    repo.full_name = "owner/repo"
    repo.description = "A repo"
    repo.stargazers_count = 5
    repo.forks_count = 2
    repo.default_branch = "main"
    client.get_repository.return_value = repo
    mock_generate.return_value = client
    out = StringIO()
    call_command("github", "--repo", "owner/repo", stdout=out)
    output = out.getvalue()
    assert "Repository found: owner/repo" in output
    client.get_repository.assert_called_once_with("owner", "repo")


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_raises_when_repo_missing(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    client.get_repository.return_value = None
    mock_generate.return_value = client
    with pytest.raises(CommandError):
        call_command("github", "--repo", "owner/missing", stdout=StringIO())


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_lists_commits_with_filters(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    client.get_repository.return_value = MagicMock(full_name="owner/repo")
    client.get_repository_commits.return_value = [_fake_commit()]
    mock_generate.return_value = client
    out = StringIO()
    call_command(
        "github",
        "--repo",
        "owner/repo",
        "--commits",
        "--days",
        "7",
        "--branch",
        "dev",
        stdout=out,
    )
    output = out.getvalue()
    assert "Found 1 commits" in output
    _, kwargs = client.get_repository_commits.call_args
    assert kwargs["branch"] == "dev"
    assert kwargs["owner"] == "owner"
    assert kwargs["repo_name"] == "repo"


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_warns_when_no_commits(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    client.get_repository.return_value = MagicMock(full_name="owner/repo")
    client.get_repository_commits.return_value = []
    mock_generate.return_value = client
    out = StringIO()
    call_command("github", "--repo", "owner/repo", "--commits", stdout=out)
    assert "No commits found in the past 1 days" in out.getvalue()


@patch("fartemis.social.management.commands.github.APIClientFactory.generate")
def test_github_command_shows_commit_details(mock_generate):
    client = MagicMock()
    client.check_credentials.return_value = {"login": "ada", "name": "Ada", "valid": True}
    client.get_repository.return_value = MagicMock(full_name="owner/repo")
    client.get_commit_details.return_value = _fake_commit()
    mock_generate.return_value = client
    out = StringIO()
    call_command("github", "--repo", "owner/repo", "--commit", "a" * 40, stdout=out)
    output = out.getvalue()
    assert "Commit details" in output
    assert "Additions: 3" in output
    assert "fartemis/a.py" in output


# github_content_generator command ---------------------------------------------


@patch(
    "fartemis.social.management.commands.github_content_generator.GitHubIntegrationController"
)
def test_generator_dry_run_makes_no_rows(mock_controller):
    controller = MagicMock()
    controller.version = "0.1.2"
    controller.fetch_recent_commits.return_value = [_fake_commit()]
    controller.generate_commit_summary.return_value = _summary()
    controller.generate_documentation.return_value = "DOC"
    mock_controller.return_value = controller
    out = StringIO()
    call_command("github_content_generator", "--dry-run", stdout=out)
    assert "Dry run - no database changes made" in out.getvalue()
    assert PublishContent.objects.count() == 0
    assert DocumentationEntry.objects.count() == 0


@patch(
    "fartemis.social.management.commands.github_content_generator.GitHubIntegrationController"
)
def test_generator_creates_content_and_documentation(mock_controller):
    controller = MagicMock()
    controller.version = "0.1.2"
    commit = _fake_commit(sha="c" * 40)
    controller.fetch_recent_commits.return_value = [commit]
    controller.generate_commit_summary.return_value = _summary()
    controller.generate_documentation.return_value = "## changelog"
    mock_controller.return_value = controller
    out = StringIO()
    call_command("github_content_generator", stdout=out)
    content = PublishContent.objects.get()
    assert content.origin_id == commit.sha
    assert content.status == "ready"
    assert content.content_type == "commit_summary"
    doc = DocumentationEntry.objects.get()
    assert doc.publish_content_id == content.id
    assert doc.doc_type == "changelog"
    assert doc.commit_sha == commit.sha
    assert "Created content" in out.getvalue()


@patch(
    "fartemis.social.management.commands.github_content_generator.GitHubIntegrationController"
)
def test_generator_warns_when_no_commits(mock_controller):
    controller = MagicMock()
    controller.fetch_recent_commits.return_value = []
    mock_controller.return_value = controller
    out = StringIO()
    call_command("github_content_generator", stdout=out)
    assert "No commits found in the specified timeframe" in out.getvalue()
    assert PublishContent.objects.count() == 0


@patch(
    "fartemis.social.management.commands.github_content_generator.GitHubIntegrationController"
)
def test_generator_verbose_previews_content(mock_controller):
    controller = MagicMock()
    controller.version = "0.1.2"
    controller.fetch_recent_commits.return_value = [_fake_commit()]
    controller.generate_commit_summary.return_value = _summary()
    controller.generate_documentation.return_value = "DOC"
    mock_controller.return_value = controller
    out = StringIO()
    call_command("github_content_generator", "--dry-run", "--verbose", stdout=out)
    output = out.getvalue()
    assert "SOCIAL MEDIA CONTENT PREVIEW" in output
    assert "CHANGELOG ENTRY PREVIEW" in output
