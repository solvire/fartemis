"""Tests for the reusable Slack transport.

The HTTP transport (``requests.post``) is the only thing mocked; URL
handling, payload shaping, config failure and error mapping all run for
real. No network.
"""

import json
from unittest.mock import Mock
from unittest.mock import patch

import pytest
import requests

from fartemis.monitoring.messaging import MessagingError
from fartemis.monitoring.messaging import send_slack_message

POST_PATH = "fartemis.monitoring.messaging.requests.post"


def _response(status_code=200, text="ok"):
    response = Mock(spec=requests.Response)
    response.status_code = status_code
    response.text = text
    return response


def test_posts_text_to_webhook(settings):
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    with patch(POST_PATH, return_value=_response()) as post:
        send_slack_message("hello alert")

    args, kwargs = post.call_args
    assert args[0] == "https://hooks.slack.test/services/T/1/2"
    assert json.loads(kwargs["data"]) == {"text": "hello alert"}
    assert kwargs["headers"] == {"Content-Type": "application/json"}


def test_posts_blocks_when_provided(settings):
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": "Body"}}]
    with patch(POST_PATH, return_value=_response()) as post:
        send_slack_message("hello alert", blocks=blocks)

    args, kwargs = post.call_args
    assert json.loads(kwargs["data"]) == {"text": "hello alert", "blocks": blocks}


def test_explicit_webhook_url_wins(settings):
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/from-settings"
    with patch(POST_PATH, return_value=_response()) as post:
        send_slack_message("hello alert", webhook_url="https://hooks.slack.test/explicit")

    args, _kwargs = post.call_args
    assert args[0] == "https://hooks.slack.test/explicit"


def test_missing_webhook_url_raises_messaging_error(settings):
    settings.SLACK_WEBHOOK_URL = ""
    with pytest.raises(MessagingError, match="SLACK_WEBHOOK_URL"):
        send_slack_message("hello alert")


def test_empty_message_raises_messaging_error():
    with pytest.raises(MessagingError, match="text"):
        send_slack_message("")


def test_http_error_raises_messaging_error(settings):
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    with patch(POST_PATH, return_value=_response(500, "server error")), pytest.raises(
        MessagingError, match="HTTP 500",
    ):
        send_slack_message("hello alert")


def test_network_error_raises_messaging_error(settings):
    settings.SLACK_WEBHOOK_URL = "https://hooks.slack.test/services/T/1/2"
    with patch(
        POST_PATH, side_effect=requests.ConnectionError("refused"),
    ), pytest.raises(MessagingError, match="request failed"):
        send_slack_message("hello alert")
