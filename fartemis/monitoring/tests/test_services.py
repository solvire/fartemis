"""Tests for the alert orchestration layer.

The transports (``send_slack_message`` and ``sentry_sdk.capture_message``)
are mocked; the channel orchestration, failure handling and level mapping
run for real. No network, no database.
"""

from unittest.mock import patch

import pytest

from fartemis.monitoring.services import send_alert
from fartemis.monitoring.services import sentry_configured

SEND_SLACK_PATH = "fartemis.monitoring.services.send_slack_message"


def _ok_sentry():
    """Stub sentry_configured so the sentry capture proceeds."""
    return True


class TestSendAlert:
    def test_slack_only_default(self):
        with patch(SEND_SLACK_PATH) as slack:
            sent = send_alert("warning", "system", "Needs attention")
        assert sent == ["slack"]
        slack.assert_called_once_with("Needs attention")

    def test_slack_failure_never_raises(self):
        with patch(SEND_SLACK_PATH, side_effect=Exception("webhook down")):
            sent = send_alert("warning", "system", "Needs attention")
        assert sent == []

    def test_unknown_channel_is_skipped(self):
        with patch(SEND_SLACK_PATH):
            sent = send_alert(
                "warning", "system", "Needs attention", channels=["slack", "bogus"],
            )
        assert sent == ["slack"]

    def test_sentry_capture_with_level_mapping(self):
        with (
            patch(SEND_SLACK_PATH),
            patch("fartemis.monitoring.services.sentry_configured", return_value=True),
            patch("sentry_sdk.capture_message") as capture,
        ):
            sent = send_alert(
                "critical", "cron", "Nightly job failed", channels=["sentry"],
            )
        assert sent == ["sentry"]
        capture.assert_called_once()
        args, kwargs = capture.call_args
        assert args[0] == "Nightly job failed"
        assert kwargs["level"] == "fatal"

    @pytest.mark.parametrize(
        ("level", "expected"),
        [("info", "info"), ("warning", "warning"), ("critical", "fatal")],
    )
    def test_sentry_level_mapping(self, level, expected):
        with (
            patch(SEND_SLACK_PATH),
            patch("fartemis.monitoring.services.sentry_configured", return_value=True),
            patch("sentry_sdk.capture_message") as capture,
        ):
            send_alert(level, "system", "msg", channels=["sentry"])
        assert capture.call_args.kwargs["level"] == expected

    def test_sentry_not_configured_records_nothing(self):
        with (
            patch(SEND_SLACK_PATH),
            patch("fartemis.monitoring.services.sentry_configured", return_value=False),
            patch("sentry_sdk.capture_message") as capture,
        ):
            sent = send_alert("warning", "system", "msg", channels=["sentry"])
        assert sent == []
        capture.assert_not_called()

    def test_slack_and_sentry_both_succeed(self):
        with (
            patch(SEND_SLACK_PATH),
            patch("fartemis.monitoring.services.sentry_configured", return_value=True),
            patch("sentry_sdk.capture_message"),
        ):
            sent = send_alert(
                "warning", "system", "msg", channels=["slack", "sentry"],
            )
        assert set(sent) == {"slack", "sentry"}

    def test_sentry_failure_never_raises(self):
        with (
            patch(SEND_SLACK_PATH),
            patch("fartemis.monitoring.services.sentry_configured", return_value=True),
            patch("sentry_sdk.capture_message", side_effect=Exception("boom")),
        ):
            sent = send_alert("warning", "system", "msg", channels=["sentry"])
        assert sent == []

    def test_logger_swallows_failure(self, caplog):
        with (
            patch(SEND_SLACK_PATH, side_effect=Exception("down")),
            caplog.at_level("ERROR"),
        ):
            send_alert("warning", "system", "msg")
        assert "Failed to send Slack alert" in caplog.text


class TestSentryConfigured:
    def test_not_configured_when_sentry_sdk_missing(self):
        with patch.dict("sys.modules", {"sentry_sdk": None}):
            assert sentry_configured() is False

    def test_not_configured_without_dsn(self):
        from unittest.mock import Mock

        with patch("sentry_sdk.get_client", return_value=Mock(dsn=None)):
            assert sentry_configured() is False

    def test_configured_with_dsn(self):
        from unittest.mock import Mock

        with patch("sentry_sdk.get_client", return_value=Mock(dsn="http://x/1")):
            assert sentry_configured() is True
