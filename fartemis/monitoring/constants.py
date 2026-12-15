"""Choice/enum constants for the monitoring package.

Single source of truth for every ``choices=`` / enum-like ``default=``
string. ``level`` and ``source`` are operator-facing enums, not storage
keys - the values are written into Slack/Sentry payloads, so they must not
change.
"""

# AlertEvent.level is not stored (stateless); these are for payloads.
LEVEL_INFO = "info"
LEVEL_WARNING = "warning"
LEVEL_CRITICAL = "critical"
LEVEL_CHOICES = [
    (LEVEL_INFO, "Info"),
    (LEVEL_WARNING, "Warning"),
    (LEVEL_CRITICAL, "Critical"),
]

# AlertEvent.source
SOURCE_SYSTEM = "system"
SOURCE_CRON = "cron"
SOURCE_JOBBOARDS = "jobboards"
SOURCE_CHOICES = [
    (SOURCE_SYSTEM, "System"),
    (SOURCE_CRON, "Cron"),
    (SOURCE_JOBBOARDS, "Jobboards"),
]

# Channels send_alert can dispatch to.
CHANNEL_SLACK = "slack"
CHANNEL_SENTRY = "sentry"
SUPPORTED_CHANNELS = [CHANNEL_SLACK, CHANNEL_SENTRY]
DEFAULT_CHANNELS = [CHANNEL_SLACK]

# Map alert levels to Sentry's accepted severity strings.
SENTRY_LEVEL_MAP = {
    LEVEL_INFO: "info",
    LEVEL_WARNING: "warning",
    LEVEL_CRITICAL: "fatal",
}

DEFAULT_SUBJECT = "fartemis"
