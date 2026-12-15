# 2026-12-15 - Sentry wiring (settings-only)

## What
Wired Sentry into the app, based on the insignia project's setup
(`~/Documents/projects/trading/insignia`), with the operator-updated
`SENTRY_DSN` in `.env`. Scope: settings-only, production-only.

## Changes

- `config/settings/base.py`: removed the dead Sentry block (legacy raven
  comments, a `sentry-sdk` import nothing used) and the redundant
  `SECURE_SSL_REDIRECT` / `SECURE_HSTS_INCLUDE_SUBDOMAINS` /
  `SECURE_CONTENT_TYPE_NOSNIFF` env reads. All three stay in
  `config/settings/production.py`, which re-sets them with the same defaults.
- `config/settings/production.py`: added `send_default_pii=False` to the
  existing `sentry_sdk.init` (Django + Logging integrations only, per the
  operator; Celery/Redis stay commented), and a `sentry_sdk` ERROR logger in
  `LOGGING` that swallows SDK-internal noise. Unchanged: DSN required from
  the environment, `environment` default `production`, `traces_sample_rate`
  default `0.0` (errors only).
- `requirements/production.txt`: unchanged - `sentry-sdk==2.27.0` is already
  pinned there; local/test intentionally do not get it (Sentry is
  production-only).

## Behavior

- Production (`config.settings.production`): initializes Sentry at import
  time; boot fails loudly if `SENTRY_DSN` is unset.
- Local / test: no Sentry initialization; nothing is sent.

## Tests

- `tests/test_sentry_settings.py` (new): boots the real local and production
  settings modules in subprocesses (with a fake DSN/env) and asserts local/test
  stay silent while production initializes Sentry with the expected integrations,
  environment, trace rate and `send_default_pii=False`.
- Full suite: `env/bin/python -m pytest -n auto --tb=short -q` ->
  532 collected: 521 passed, 4 skipped, 7 xfailed (3 new tests).

## Notes

- `.env` itself was never read or edited; only `tools/env.py show` (key
  names) was used to confirm `SENTRY_DSN` is set.
- The production deploy already maps `SENTRY_DSN` from the cluster secret
  (`apps/fartemis/deployment.yaml`); nothing to change there.
