"""
Smoke-test the alerting pipeline (Slack webhook + Sentry).

Run after configuring SLACK_WEBHOOK_URL and SENTRY_DSN to confirm both
transports work end-to-end. ``--raise-exception`` exercises Sentry's
exception capture path; it never posts to Slack.
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from fartemis.monitoring.constants import LEVEL_CHOICES
from fartemis.monitoring.constants import SOURCE_CHOICES
from fartemis.monitoring.constants import SUPPORTED_CHANNELS
from fartemis.monitoring.services import send_alert
from fartemis.monitoring.services import sentry_configured


class Command(BaseCommand):
    help = "Send a test alert through the monitoring pipeline (Slack + Sentry)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--level",
            default="warning",
            choices=[key for key, _label in LEVEL_CHOICES],
            help="Alert level (default: warning).",
        )
        parser.add_argument(
            "--source",
            default="system",
            choices=[key for key, _label in SOURCE_CHOICES],
            help="Alert source (default: system).",
        )
        parser.add_argument(
            "--message",
            default="fartemis test alert: monitoring pipeline is wired up.",
            help="Alert message body.",
        )
        parser.add_argument(
            "--channels",
            default="slack,sentry",
            help="Comma-separated channels (default: slack,sentry). "
            "Valid values: " + ",".join(SUPPORTED_CHANNELS),
        )
        parser.add_argument(
            "--raise-exception",
            action="store_true",
            help="Raise a real exception (to test Sentry exception capture).",
        )

    def _local_settings(self):
        module = getattr(settings, "DJANGO_SETTINGS_MODULE", "")
        return module.endswith(".local")

    def handle(self, *args, **options):
        channels = [c.strip() for c in options["channels"].split(",") if c.strip()]
        invalid = [c for c in channels if c not in SUPPORTED_CHANNELS]
        if invalid:
            report = (
                f"unknown channel(s): {', '.join(invalid)} "
                f"(valid: {', '.join(SUPPORTED_CHANNELS)})"
            )
            self.stderr.write(self.style.ERROR(report))
            return

        if options["raise_exception"]:
            self.stdout.write("Raising a test exception for Sentry capture...")
            message = "fartemis synthetic test exception - Sentry capture check."

            def _raise_synthetic():
                raise RuntimeError(message)

            try:
                _raise_synthetic()
            except RuntimeError:
                import sentry_sdk

                if not sentry_configured():
                    self.stdout.write(
                        self.style.ERROR(
                            "Sentry is not initialized under local/test "
                            "settings - nothing would be captured.",
                        ),
                    )
                    return
                try:
                    sentry_sdk.capture_exception()
                    self.stdout.write(
                        self.style.SUCCESS("Captured exception via Sentry."),
                    )
                except Exception as exc:  # noqa: BLE001 - never raise from a smoke test
                    self.stdout.write(
                        self.style.ERROR(f"Sentry capture failed ({exc})"),
                    )
            return

        if self._local_settings() and "slack" in channels:
            if getattr(settings, "SLACK_WEBHOOK_URL", ""):
                self.stdout.write(
                    self.style.WARNING(
                        "LOCAL SETTINGS: this will post to the real Slack "
                        "webhook (SLACK_WEBHOOK_URL from .env). Ctrl-C to abort.",
                    ),
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        "LOCAL SETTINGS: SLACK_WEBHOOK_URL is empty - "
                        "nothing will be posted.",
                    ),
                )

        sent_to = send_alert(
            level=options["level"],
            source=options["source"],
            message=options["message"],
            channels=channels,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Test alert dispatched. level={options['level']} "
                f"source={options['source']} sent_to={sent_to}",
            ),
        )
