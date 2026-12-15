"""Tests for the send_test_alert management command.

The transports (``send_alert`` and ``sentry_sdk.capture_exception``) are
mocked; argument parsing, channel validation and messaging all run for
real. No network, no database.
"""

import io
from unittest.mock import patch

from django.core.management import call_command

SEND_ALERT_PATH = "fartemis.monitoring.management.commands.send_test_alert.send_alert"


def _run(*args):
    out = io.StringIO()
    err = io.StringIO()
    call_command("send_test_alert", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_dispatches_default_channels():
    with patch(SEND_ALERT_PATH, return_value=["slack", "sentry"]) as alert:
        out, err = _run()
    assert err == ""
    assert "level=warning" in out
    assert "source=system" in out
    assert "sent_to=['slack', 'sentry']" in out
    kwargs = alert.call_args.kwargs
    assert kwargs["channels"] == ["slack", "sentry"]


def test_channels_flag_parses_comma_list():
    with patch(SEND_ALERT_PATH, return_value=["slack"]) as alert:
        out, err = _run("--channels", "slack")
    assert err == ""
    assert alert.call_args.kwargs["channels"] == ["slack"]


def test_unknown_channel_is_rejected():
    with patch(SEND_ALERT_PATH) as alert:
        out, err = _run("--channels", "slack,bogus")
    assert err != ""
    assert "unknown channel" in err
    alert.assert_not_called()


def test_custom_level_source_message():
    with patch(SEND_ALERT_PATH, return_value=["slack"]) as alert:
        out, _err = _run(
            "--level", "critical", "--source", "cron", "--message", "Job failed",
        )
    kwargs = alert.call_args.kwargs
    assert kwargs["level"] == "critical"
    assert kwargs["source"] == "cron"
    assert kwargs["message"] == "Job failed"
    assert "level=critical" in out


SCONFIGURED_PATH = (
    "fartemis.monitoring.management.commands.send_test_alert.sentry_configured"
)


def test_raise_exception_without_sentry_configured_reports_honestly(capsys):
    with (
        patch(SEND_ALERT_PATH),
        patch(SCONFIGURED_PATH, return_value=False),
    ):
        out, err = _run("--raise-exception")
    assert "Sentry is not initialized" in out
    assert "Captured exception" not in out


def test_raise_exception_captures_via_sentry():
    with (
        patch(SEND_ALERT_PATH),
        patch(SCONFIGURED_PATH, return_value=True),
        patch("sentry_sdk.capture_exception") as capture,
    ):
        out, err = _run("--raise-exception")
    capture.assert_called_once()
    assert "Captured exception via Sentry" in out


def test_local_mode_warns_loudly_about_real_webhook(settings):
    settings.DJANGO_SETTINGS_MODULE = "config.settings.local"
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    with patch(SEND_ALERT_PATH, return_value=["slack"]):
        out, _err = _run()
    assert "LOCAL SETTINGS" in out
    assert "real Slack webhook" in out


def test_local_mode_without_webhook_url_reports_nothing_posted(settings):
    settings.DJANGO_SETTINGS_MODULE = "config.settings.local"
    settings.SLACK_WEBHOOK_URL = ""
    with patch(SEND_ALERT_PATH, return_value=[]):
        out, _err = _run()
    assert "nothing will be posted" in out


def test_non_local_mode_does_not_warn(settings):
    settings.DJANGO_SETTINGS_MODULE = "config.settings.production"
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    with patch(SEND_ALERT_PATH, return_value=["slack"]):
        out, _err = _run()
    assert "LOCAL SETTINGS" not in out
