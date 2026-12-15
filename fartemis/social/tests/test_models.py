"""Functional tests for the social app models.

Covers the behaviour called out for this domain: auto-generated profile
URLs on ``UserSocialProfile``/``CompanySocialProfile``, the deterministic
``PublishContent`` content hash and its uniqueness, and the
``CommunicationLog`` field defaults.
"""

import hashlib

import pytest
from django.db import IntegrityError
from django.db import transaction

from fartemis.social.constants import ContentStatus
from fartemis.social.constants import ContentType
from fartemis.social.constants import PublicationStatus
from fartemis.social.constants import Social
from fartemis.social.models import CommunicationLog
from fartemis.social.models import PublishContent
from fartemis.social.models import SocialPlatform
from fartemis.social.tests.factories import CommunicationLogFactory
from fartemis.social.tests.factories import CompanySocialProfileFactory
from fartemis.social.tests.factories import PublishContentFactory
from fartemis.social.tests.factories import SocialPlatformFactory
from fartemis.social.tests.factories import UserSocialProfileFactory

pytestmark = pytest.mark.django_db


# SocialPlatform ---------------------------------------------------------------


def test_social_platform_str_is_its_name():
    platform = SocialPlatformFactory(name="LinkedIn")
    assert str(platform) == "LinkedIn"


# UserSocialProfile ------------------------------------------------------------


def test_user_social_profile_auto_generates_profile_url():
    platform = SocialPlatformFactory(base_url="https://bsky.app/profile")
    profile = UserSocialProfileFactory(platform=platform, username="ada.bsky.social")
    assert profile.profile_url == "https://bsky.app/profile/ada.bsky.social"


def test_user_social_profile_auto_url_strips_trailing_slash():
    platform = SocialPlatformFactory(base_url="https://linkedin.com/in/")
    profile = UserSocialProfileFactory(platform=platform, username="ada")
    assert profile.profile_url == "https://linkedin.com/in/ada"


def test_user_social_profile_keeps_explicit_profile_url():
    platform = SocialPlatformFactory(base_url="https://linkedin.com/in/")
    profile = UserSocialProfileFactory(
        platform=platform,
        username="ada",
        profile_url="https://custom.example/ada",
    )
    assert profile.profile_url == "https://custom.example/ada"


def test_user_social_profile_url_persisted_to_db():
    platform = SocialPlatformFactory(base_url="https://x.com/")
    profile = UserSocialProfileFactory(platform=platform, username="acme")
    profile.refresh_from_db()
    assert profile.profile_url == "https://x.com/acme"


def test_user_social_profile_str_includes_user_platform_username():
    profile = UserSocialProfileFactory(username="ada")
    assert str(profile) == f"{profile.user} on {profile.platform}: ada"


def test_user_social_profile_unique_per_user_platform_username():
    profile = UserSocialProfileFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        UserSocialProfileFactory(
            user=profile.user,
            platform=profile.platform,
            username=profile.username,
        )


def test_user_social_profile_defaults_is_public():
    profile = UserSocialProfileFactory()
    assert profile.is_public is True


# CompanySocialProfile ---------------------------------------------------------


def test_company_social_profile_auto_generates_profile_url():
    platform = SocialPlatformFactory(base_url="https://x.com/")
    profile = CompanySocialProfileFactory(platform=platform, username="acme")
    assert profile.profile_url == "https://x.com/acme"


def test_company_social_profile_auto_url_strips_trailing_slash():
    platform = SocialPlatformFactory(base_url="https://www.linkedin.com/company/")
    profile = CompanySocialProfileFactory(platform=platform, username="acme")
    assert profile.profile_url == "https://www.linkedin.com/company/acme"


def test_company_social_profile_keeps_explicit_profile_url():
    platform = SocialPlatformFactory(base_url="https://x.com/")
    profile = CompanySocialProfileFactory(
        platform=platform,
        username="acme",
        profile_url="https://custom.example/acme",
    )
    assert profile.profile_url == "https://custom.example/acme"


def test_company_social_profile_str_includes_company_platform_username():
    profile = CompanySocialProfileFactory(username="acme")
    assert str(profile) == f"{profile.company} on {profile.platform}: acme"


# PublishContent ---------------------------------------------------------------


def _expected_hash(title, body, short_content="", micro_content="", origin_type="", origin_id=""):
    raw = f"{title}|{body}|{short_content}|{micro_content}|{origin_type}|{origin_id}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_publish_content_generates_sha256_hash_of_core_fields():
    content = PublishContentFactory(
        title="Release",
        body="Body text",
        short_content="short",
        micro_content="micro",
        origin_type="github",
        origin_id="abc123",
    )
    assert content.content_hash == _expected_hash(
        "Release", "Body text", "short", "micro", "github", "abc123"
    )


def test_publish_content_same_content_produces_same_hash():
    first = PublishContentFactory(
        title="Release",
        body="Body text",
        origin_type="github",
        origin_id="sha-1",
    )
    duplicate = PublishContent(
        title="Release",
        body="Body text",
        origin_type="github",
        origin_id="sha-1",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        duplicate.save()
    assert duplicate.content_hash == first.content_hash


def test_publish_content_different_content_produces_different_hash():
    first = PublishContentFactory(title="One", body="Body text")
    second = PublishContentFactory(title="Two", body="Body text")
    assert first.content_hash != second.content_hash


def test_publish_content_hash_is_unique_constraint():
    PublishContentFactory(content_hash="deadbeef" * 8)
    with pytest.raises(IntegrityError), transaction.atomic():
        PublishContentFactory(content_hash="deadbeef" * 8)


def test_publish_content_keeps_explicit_hash():
    content = PublishContentFactory(content_hash="cafebabe")
    assert content.content_hash == "cafebabe"


def test_publish_content_defaults():
    content = PublishContentFactory()
    assert content.status == ContentStatus.DRAFT
    assert content.content_type == ContentType.OTHER
    assert content.hashtags == []


def test_publish_content_str_prefers_title():
    content = PublishContentFactory(title="Release notes")
    assert str(content) == "Release notes"


def test_publish_content_str_falls_back_to_type_and_id():
    content = PublishContentFactory(title="")
    assert str(content) == f"{ContentType.OTHER} - {content.id}"


# CommunicationLog -------------------------------------------------------------


def test_communication_log_defaults():
    log = CommunicationLogFactory()
    assert log.status == PublicationStatus.PENDING
    assert log.content_type == ContentType.OTHER
    assert log.hashtags == []
    assert log.engagement_metrics == {}
    assert log.published_at is None
    assert log.metrics_updated_at is None
    assert log.error_message == ""
    assert log.external_id == ""
    assert log.external_url == ""
    assert log.content_title == ""
    assert log.content_body == ""


def test_communication_log_platform_is_stored():
    log = CommunicationLogFactory(platform=Social.LINKEDIN)
    assert log.platform == Social.LINKEDIN


def test_communication_log_allows_valid_platform_choice():
    log = CommunicationLogFactory(platform=Social.BLUESKY)
    log.full_clean(exclude=["source_content"])


def test_communication_log_str_uses_title_when_present():
    log = CommunicationLogFactory(content_title="Hello world")
    assert str(log) == f"{Social.BLUESKY} post: Hello world"


def test_communication_log_str_falls_back_to_id():
    log = CommunicationLogFactory()
    assert str(log) == f"{Social.BLUESKY} post: {log.id}"
