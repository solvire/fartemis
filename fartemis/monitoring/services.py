"""Operational alerting operations.

``send_alert`` is the single entry point for operational alerts: it fans
out across the supported channels and never raises. Transport failures are
logged and swallowed so a broken notifier can never take down the daemon or
job that depends on it. Alert payloads are built here; transports live in
``messaging.py`` - do not call requests directly from callers.
"""

import logging

from fartemis.monitoring.constants import CHANNEL_SENTRY
from fartemis.monitoring.constants import CHANNEL_SLACK
from fartemis.monitoring.constants import DEFAULT_CHANNELS
from fartemis.monitoring.constants import SENTRY_LEVEL_MAP
from fartemis.monitoring.messaging import send_slack_message

logger = logging.getLogger(__name__)


def sentry_configured():
    """Return True when Sentry is initialized with a DSN."""
    try:
        import sentry_sdk
    except ImportError:
        return False
    client = sentry_sdk.get_client()
    return bool(getattr(client, "dsn", None))


def send_alert(level, source, message, channels=None):
    """Dispatch an operational alert to the requested channels.

    Args:
        level: One of ``constants.LEVEL_*`` (payload-only, never stored).
        source: One of ``constants.SOURCE_*``.
        message: Operational message body, e.g. "Job 'x' failed: ...".
        channels: Iterable of ``'slack'`` / ``'sentry'``. Defaults to
            ``['slack']``.

    Returns:
        The list of channels that delivered without raising.

    Never raises - alerting failures are logged and recorded in the return
    value. Slack is never posted for raw exceptions; that path belongs to
    Sentry's own error capture.
    """
    sent_to = []

    if channels is None:
        channels = list(DEFAULT_CHANNELS)

    if CHANNEL_SLACK in channels:
        try:
            send_slack_message(message)
            sent_to.append(CHANNEL_SLACK)
        except Exception:
            logger.exception("Failed to send Slack alert: %s", message)

    if CHANNEL_SENTRY in channels:
        try:
            import sentry_sdk

            if sentry_configured():
                sentry_sdk.capture_message(
                    message,
                    level=SENTRY_LEVEL_MAP.get(level, "error"),
                )
                sent_to.append(CHANNEL_SENTRY)
            else:
                logger.info(
                    "Sentry not initialized under local/test "
                    "settings - skipping sentry alert: %s",
                    message,
                )
        except Exception:
            logger.exception("Failed to capture Sentry alert: %s", message)

    return sent_to
