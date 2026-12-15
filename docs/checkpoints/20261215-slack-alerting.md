# 2026-12-15 - Operational Slack alerting + Sentry test command

## What

Added a stateless operational alerting package (`fartemis/monitoring`) and
a `send_test_alert` management command, based on the insignia monitoring
pattern. Exceptions stay owned by Sentry (already wired in the production
settings); Slack is for operational alerts, never for raw exception capture.

## Architecture

- `fartemis/monitoring/messaging.py` - reusable transport: `send_slack_message`
  (text + optional Block Kit blocks, `SLACK_WEBHOOK_URL` from settings,
  10s timeout, raises `MessagingError` on config/transport failure).
- `fartemis/monitoring/constants.py` - levels (info/warning/critical),
  sources (system/cron/jobboards), channels (slack/sentry), and the
  alert-level -> Sentry severity map (info->info, warning->warning,
  critical->fatal).
- `fartemis/monitoring/services.py` - `send_alert(level, source, message,
  channels)`: never raises; logs failures and records only the channels that
  actually delivered; `sentry_configured()` probes DSN presence so the sentry
  channel is reported honestly (local/test stay silent).
- `fartemis/monitoring/management/commands/send_test_alert.py` - mirrors
  insignia's smoke test: `--level`, `--source`, `--message`, `--channels`,
  `--raise-exception` (exercises Sentry exception capture only; never posts
  to Slack). Channel names validated; invalid channels are rejected.

No models, no migrations, no schema changes. Slack posts are operational
alerts; exceptions flow through Sentry only (per the operator's decision;
use Sentry's native Slack integration in the Sentry project if Slack-on-error
is wanted).

## Files

- new: `fartemis/monitoring/` (init, constants, messaging, services,
  management command, tests)
- edited: `config/settings/base.py` (SLACK_WEBHOOK_URL, fartemis.monitoring
  in LOCAL_APPS), `requirements/base.txt` (requests==2.34.2)
- tests: `fartemis/monitoring/tests/` (27 tests),
  `tests/TEST_MANIFEST.md` updated

## Notes

- `requests` was already imported (jobboards) but never declared in
  requirements - now pinned (`requests==2.34.2`, the version installed).
- `SLACK_WEBHOOK_URL` is optional (default empty); `send_alert` degrades
  gracefully when unset.
- Prod deploy: `SENTRY_DSN` and `SLACK_WEBHOOK_URL` must both be in the
  cluster secret (`apps/fartemis/secret.yaml`, applied out-of-band by the
  operator) - the Sentry wiring already maps `SENTRY_DSN`, the Slack URL must
  be added by the operator.
- Did not run the live command against the real webhook (that would post a
  real message); `send_test_alert --help` verified the command registers.

## Update: local-mode loud warning

Local settings (the `.local` settings module) now print a loud warning before
posting to Slack, because `local` loads the real `SLACK_WEBHOOK_URL` from
`.env` and a bare `./manage.py send_test_alert` in local mode posts for real:

- Slack webhook configured: `LOCAL SETTINGS: this will post to the real Slack
  webhook (SLACK_WEBHOOK_URL from .env). Ctrl-C to abort.`
- Slack webhook empty: `nothing will be posted` (same warning, honest
  wording).

The warning only appears on the normal send path (never for
`--raise-exception`, which posts nothing) and never in production or test
(detected via `settings.DJANGO_SETTINGS_MODULE`, which under pytest-django
is set via the test settings module config).

Also aligned the sentry skip log wording with the command: `Sentry not
initialized under local/test settings` (was `Sentry not configured`, which
misled in local mode).
