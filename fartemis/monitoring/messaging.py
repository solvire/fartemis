"""Reusable transports for outbound notifications.

Transports raise :class:`MessagingError` on failure (missing config,
transport error, non-2xx response). Callers that do not want alerting to
take down the code path that depends on it should go through
``services.send_alert``, which catches and degrades.
"""

import json
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 10
HTTP_ERROR_MIN = 400


class MessagingError(Exception):
    """Raised when a transport cannot deliver a message or is misconfigured."""


def send_slack_message(text, webhook_url=None, blocks=None, timeout=DEFAULT_TIMEOUT_S):
    """Post a message to the configured Slack webhook.

    Args:
        text: The text body (required; always sent, used as the fallback).
        webhook_url: Override URL; falls back to ``settings.SLACK_WEBHOOK_URL``.
        blocks: Optional Slack Block Kit blocks for rich formatting.
        timeout: Seconds before the request is aborted.

    Returns:
        The :class:`requests.Response` on HTTP success.

    Raises:
        MessagingError: If the webhook URL is missing, the request fails,
            or Slack answers non-2xx.
    """
    if not text:
        message = "message text is required"
        raise MessagingError(message)

    url = webhook_url or getattr(settings, "SLACK_WEBHOOK_URL", "")
    if not url:
        message = "SLACK_WEBHOOK_URL is not configured"
        raise MessagingError(message)

    payload = {"text": text}
    if blocks:
        payload["blocks"] = blocks

    try:
        response = requests.post(
            url,
            data=json.dumps(payload),
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        message = f"slack webhook request failed: {exc}"
        raise MessagingError(message) from exc

    if response.status_code >= HTTP_ERROR_MIN:
        message = f"slack webhook returned HTTP {response.status_code}"
        raise MessagingError(message)

    return response
