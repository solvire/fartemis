"""Functional tests for the social GitHub integration controller.

``controllers.py`` imports ``clients`` (which imports the ``atproto`` SDK at
module load), so the module is skipped when that external SDK is absent. All
GitHub and LLM access is mocked; no network call is made.
"""

import types
from datetime import datetime
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.django_db

try:
    from fartemis.social.constants import ContentOrigin
    from fartemis.social.constants import ContentStatus
    from fartemis.social.constants import ContentType
    from fartemis.social.controllers import GitHubIntegrationController
    from fartemis.social.models import DocumentationEntry
    from fartemis.social.models import PublishContent
except ImportError as exc:  # pragma: no cover - environment guard
    pytest.skip(
        f"social.controllers cannot be imported (external SDK missing): {exc}",
        allow_module_level=True,
    )


def _fake_commit(sha="a" * 40, message="Do a thing", author="Ada", date=None):
    return types.SimpleNamespace(
        sha=sha,
        commit=types.SimpleNamespace(
            message=message,
            author=types.SimpleNamespace(
                name=author,
                date=date or datetime(2024, 1, 1, 12, 0, 0),
            ),
        ),
    )


def _fake_file(filename, status="added", additions=1, deletions=0, patch=""):
    return types.SimpleNamespace(
        filename=filename,
        status=status,
        additions=additions,
        deletions=deletions,
        patch=patch,
    )


def _python_file_analysis():
    return {
        "filename": "fartemis/a.py",
        "status": "added",
        "additions": 1,
        "deletions": 0,
        "patch": "+x = 1\n",
        "extension": "py",
        "classes": [],
        "functions": [],
        "docstrings": [],
    }


def _controller(version="1.0.0", repo_owner="owner", repo_name="repo"):
    with patch("fartemis.social.controllers.APIClientFactory.generate") as mock_gen:
        controller = GitHubIntegrationController(
            repo_owner=repo_owner,
            repo_name=repo_name,
            version=version,
        )
    controller.github_client = mock_gen.return_value
    return controller


# Construction -----------------------------------------------------------------


def test_init_uses_provided_repo_and_version():
    controller = _controller(repo_owner="acme", repo_name="widget", version="2.1.0")
    assert controller.repo_owner == "acme"
    assert controller.repo_name == "widget"
    assert controller.version == "2.1.0"


def test_init_falls_back_to_settings_repo(settings):
    settings.GITHUB_REPO_OWNER = "from-settings"
    settings.GITHUB_REPO_NAME = "settings-repo"
    with patch("fartemis.social.controllers.APIClientFactory.generate"):
        controller = GitHubIntegrationController(version="0.0.1")
    assert controller.repo_owner == "from-settings"
    assert controller.repo_name == "settings-repo"


# Versioning -------------------------------------------------------------------


def test_determine_next_version_default_when_no_changelog():
    controller = _controller(version=None)
    assert controller.version == "0.1.0"


def test_determine_next_version_increments_patch():
    DocumentationEntry.objects.create(
        title="v1.2.3 - 2024-01-01",
        content="changes",
        doc_type="changelog",
    )
    controller = _controller(version=None)
    assert controller.version == "1.2.4"


# Commit fetching --------------------------------------------------------------


def test_fetch_recent_commits_passes_days_and_branch():
    controller = _controller()
    controller.github_client.get_repository_commits.return_value = ["c1", "c2"]
    commits = controller.fetch_recent_commits(days=3, branch="develop")
    assert commits == ["c1", "c2"]
    _, kwargs = controller.github_client.get_repository_commits.call_args
    assert kwargs["owner"] == "owner"
    assert kwargs["repo_name"] == "repo"
    assert kwargs["branch"] == "develop"
    assert isinstance(kwargs["since"], datetime)


# Change analysis --------------------------------------------------------------


def test_analyze_commit_changes_categorizes_files():
    controller = _controller()
    commit = _fake_commit()
    controller.github_client.get_commit_files.return_value = [
        _fake_file("fartemis/a.py", status="modified"),
        _fake_file("docs/readme.md", status="added"),
        _fake_file("old.py", status="removed"),
    ]
    controller.github_client.get_commit_stats.return_value = {
        "additions": 5,
        "deletions": 2,
        "total": 7,
    }
    analysis = controller.analyze_commit_changes(commit)
    assert analysis["commit_sha"] == commit.sha
    assert analysis["commit_message"] == "Do a thing"
    assert analysis["author"] == "Ada"
    assert analysis["file_categories"]["modified"] == ["fartemis/a.py"]
    assert analysis["file_categories"]["added"] == ["docs/readme.md"]
    assert analysis["file_categories"]["removed"] == ["old.py"]
    assert analysis["extensions"] == {"py": 2, "md": 1}
    assert analysis["directories"] == {"fartemis": 1, "docs": 1, "root": 1}
    assert analysis["stats"]["additions"] == 5


def test_analyze_file_changes_extracts_python_symbols():
    controller = _controller()
    commit = _fake_commit()
    patch_text = '+class Widget:\n+    def render(self):\n+        """Docstring."""\n'
    controller.github_client.get_commit_files.return_value = [
        _fake_file("fartemis/widget.py", status="added", patch=patch_text),
    ]
    analyses = controller.analyze_file_changes(commit)
    assert len(analyses) == 1
    assert analyses[0]["extension"] == "py"
    assert "Widget" in analyses[0]["classes"]
    assert "render" in analyses[0]["functions"]


def test_analyze_file_changes_skips_removed_and_patchless():
    controller = _controller()
    commit = _fake_commit()
    controller.github_client.get_commit_files.return_value = [
        _fake_file("gone.py", status="removed", patch="whatever"),
        _fake_file("binary.png", status="added", patch=None),
    ]
    assert controller.analyze_file_changes(commit) == []


# LLM analysis -----------------------------------------------------------------


@patch("fartemis.social.controllers.LLMClientFactory.create")
def test_analyze_code_with_llm_parses_sections(mock_create):
    llm = MagicMock()
    llm.render_prompt.return_value = "rendered prompt"
    llm.complete.return_value = {
        "text": (
            "## Functionality Summary\n"
            "Added a widget.\n"
            "## Technical Insights\n"
            "Uses a class.\n"
            "## Potential Improvements\n"
            "Add tests.\n"
            "## Documentation Notes\n"
            "Documented.\n"
        )
    }
    mock_create.return_value = llm
    controller = _controller()
    result = controller.analyze_code_with_llm([_python_file_analysis()])
    assert "Added a widget." in result["summary"]
    assert "Uses a class." in result["technical_insights"]
    assert "Add tests." in result["improvements"]
    assert "Documented." in result["documentation"]
    llm.complete.assert_called_once_with("rendered prompt")


@patch("fartemis.social.controllers.LLMClientFactory.create")
def test_analyze_code_with_llm_reports_no_python_files(mock_create):
    mock_create.return_value = MagicMock()
    controller = _controller()
    result = controller.analyze_code_with_llm([{"extension": "txt"}])
    assert result["summary"] == "No Python files were modified in this update."
    assert result["documentation"] is None


@patch("fartemis.social.controllers.LLMClientFactory.create")
def test_analyze_code_with_llm_returns_fallback_on_error(mock_create):
    llm = MagicMock()
    llm.render_prompt.return_value = "prompt"
    llm.complete.side_effect = Exception("boom")
    mock_create.return_value = llm
    controller = _controller()
    result = controller.analyze_code_with_llm([_python_file_analysis()])
    assert result["summary"] == "Error analyzing code changes."


# Summary + documentation ------------------------------------------------------


def test_generate_commit_summary_builds_platform_content():
    controller = _controller()
    commit = _fake_commit()
    analysis = {
        "commit_sha": commit.sha,
        "commit_message": "Do a thing",
        "author": "Ada",
        "date": "2024-01-01T12:00:00",
        "stats": {"additions": 10, "deletions": 3, "total": 13},
        "file_categories": {},
        "extensions": {"py": 2},
        "directories": {"fartemis": 2},
        "files": [],
    }
    insights = {"summary": "S.", "technical_insights": "T.", "improvements": "I."}
    with patch.object(controller, "analyze_commit_changes", return_value=analysis), \
        patch.object(controller, "analyze_file_changes", return_value=[]), \
        patch.object(controller, "analyze_code_with_llm", return_value=insights):
        summary = controller.generate_commit_summary([commit])
    assert summary["title"] == "Fartemis Development Update: 1 New Commits"
    assert "Do a thing" in summary["body"]
    assert "+10" in summary["short_content"]
    assert summary["hashtags"] == ["Python", "OpenSource", "JobHunting", "AI", "Development"]
    assert summary["detailed_analyses"] == [analysis]


def test_generate_commit_summary_no_commits_returns_none():
    controller = _controller()
    assert controller.generate_commit_summary([]) is None


def test_generate_documentation_contains_version_and_commit_link():
    controller = _controller(repo_owner="acme", repo_name="widget", version="2.3.4")
    summary = {
        "detailed_analyses": [
            {
                "commit_sha": "b" * 40,
                "commit_message": "Fix the thing",
                "stats": {"additions": 4, "deletions": 1},
            }
        ],
        "code_insights": {"summary": "Summary.", "improvements": "Improve."},
    }
    with patch.object(controller, "generate_commit_summary", return_value=summary):
        markdown = controller.generate_documentation([_fake_commit()])
    assert markdown.startswith("## [v2.3.4]")
    assert "Fix the thing" in markdown
    assert "https://github.com/acme/widget/commit/" + "b" * 40 in markdown
    assert "4 additions and 1 deletions" in markdown


# Persistence ------------------------------------------------------------------


def test_create_content_from_commits_saves_publish_content():
    controller = _controller()
    commit = _fake_commit(sha="c" * 40)
    summary = {
        "title": "Fartemis Development Update: 1 New Commits",
        "body": "Body",
        "short_content": "short",
        "micro_content": "micro",
        "hashtags": ["Python"],
    }
    with patch.object(controller, "fetch_recent_commits", return_value=[commit]), \
        patch.object(controller, "generate_commit_summary", return_value=summary), \
        patch.object(controller, "generate_documentation", return_value="DOC"):
        content, documentation = controller.create_content_from_commits(days=1)

    assert documentation == "DOC"
    assert content is not None
    stored = PublishContent.objects.get()
    assert stored.id == content.id
    assert stored.title == summary["title"]
    assert stored.origin_type == ContentOrigin.GITHUB
    assert stored.origin_id == commit.sha
    assert stored.content_type == ContentType.COMMIT_SUMMARY
    assert stored.status == ContentStatus.READY


def test_create_content_from_commits_no_commits_returns_none():
    controller = _controller()
    with patch.object(controller, "fetch_recent_commits", return_value=[]):
        assert controller.create_content_from_commits() == (None, None)
